<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue';
import { useAuthStore } from '../../stores/auth';
import {
  createBackup,
  deleteBackup,
  downloadBackup,
  exportBackupKeys,
  getBackupJob,
  getBackupOverview,
  importBackupKeys,
  listBackupFolders,
  restoreBackup,
  restoreBackupFile,
  saveBackupConfig,
} from '../../api/backup';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';

const auth = useAuthStore();
const canManage = computed(() => auth.can('manage_backup'));
const loading = ref(true);
const saving = ref(false);
const notice = ref('');
const error = ref('');
const format = ref('enc');
const backups = ref([]);
const encryption = ref({ encrypt: true, active_key_id: '', key_count: 0 });
const database = ref('');
const job = ref({ busy: false, action: '', message: '', error: '' });
const pollFailures = ref(0);
const page = ref(1);
const pageSize = ref(10);
const restoreName = ref('');
const restoreConfirm = ref('');
const uploadConfirm = ref('');
const dismissedRestore = ref('');
const restorePanel = ref({
  active: false,
  percent: 0,
  label: '',
  done: false,
  doneMessage: '',
  error: '',
});
const exportPass = ref('');
const exportConfirm = ref('');
const importPass = ref('');
const defaultPath = ref('');
const currentPath = ref('');
const browserOpen = ref(false);
const browserLoading = ref(false);
const browserPath = ref('');
const browserParent = ref('');
const browserFolders = ref([]);
const browserDrives = ref([]);
const browserError = ref('');
let pollTimer = null;

const form = reactive({
  backup_path: '',
  auto_backup: false,
  interval: 'daily',
  backup_time: '00:00',
  retention_days: 30,
  encrypt: true,
});

const paged = computed(() => {
  const start = (page.value - 1) * pageSize.value;
  return backups.value.slice(start, start + pageSize.value);
});

function applyOverview(data) {
  const config = data.config || {};
  form.backup_path = config.backup_path || '';
  form.auto_backup = !!config.auto_backup;
  form.interval = config.interval || 'daily';
  form.backup_time = config.backup_time || '00:00';
  form.retention_days = config.retention_days || 30;
  form.encrypt = config.encrypt !== false;
  if (!['enc', 'zip', 'sql'].includes(format.value)) {
    format.value = form.encrypt ? 'enc' : 'zip';
  }
  encryption.value = data.encryption || encryption.value;
  backups.value = data.backups || [];
  database.value = data.database || '';
  job.value = data.job || job.value;
  syncRestorePanel(job.value);
  defaultPath.value = data.default_path || '';
  currentPath.value = data.current_path || config.backup_path || '';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    applyOverview(await getBackupOverview());
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load backup settings.';
  } finally {
    loading.value = false;
  }
}

function syncRestorePanel(status) {
  if (!status || status.action !== 'restore') return;
  if (status.source && status.source !== 'upload' && !restorePanel.value.active) return;
  if (!status.busy && dismissedRestore.value && dismissedRestore.value === (status.started_at || 'done')) return;
  restorePanel.value.active = true;
  if (status.busy) {
    restorePanel.value.done = false;
    restorePanel.value.error = '';
    restorePanel.value.percent = Math.max(restorePanel.value.percent, Number(status.progress) || 0);
    restorePanel.value.label = status.progress_label || 'Restoring database...';
    return;
  }
  if (status.error) {
    restorePanel.value.done = false;
    restorePanel.value.error = status.error;
    restorePanel.value.percent = 0;
    restorePanel.value.label = '';
    return;
  }
  if (status.message || Number(status.progress) >= 100) {
    restorePanel.value.percent = 100;
    restorePanel.value.label = 'Done';
    restorePanel.value.done = true;
    restorePanel.value.doneMessage = status.message || 'Done.';
    restorePanel.value.error = '';
  }
}

function closeRestorePanel() {
  dismissedRestore.value = job.value.started_at || 'done';
  restorePanel.value = {
    active: false,
    percent: 0,
    label: '',
    done: false,
    doneMessage: '',
    error: '',
  };
}

function beginUploadRestore() {
  dismissedRestore.value = '';
  restorePanel.value = {
    active: true,
    percent: 1,
    label: 'Uploading backup file...',
    done: false,
    doneMessage: '',
    error: '',
  };
}

function startPolling() {
  stopPolling();
  pollFailures.value = 0;
  pollTimer = window.setInterval(async () => {
    try {
      const status = await getBackupJob();
      pollFailures.value = 0;
      job.value = status;
      syncRestorePanel(status);
      if (!status.busy) {
        stopPolling();
        if (status.action === 'restore' && (!status.source || status.source === 'upload')) {
          syncRestorePanel(status);
        } else if (status.error) {
          error.value = status.error;
        } else if (status.message) {
          notice.value = status.message;
        }
        try {
          applyOverview(await getBackupOverview());
        } catch (e) {
          if (status.action === 'restore') {
            syncRestorePanel(status);
            if (!status.error) {
              restorePanel.value.done = true;
              restorePanel.value.doneMessage = status.message || 'Done. Refresh the page and log in again if the portal asks.';
            }
          } else if (status.message) {
            notice.value = status.message;
          }
          if (status.action === 'restore' && status.source !== 'upload') {
            error.value = 'Restore finished. Refresh the page and log in again if the portal asks.';
          }
        }
      }
    } catch (e) {
      pollFailures.value += 1;
      if (pollFailures.value < 20) return;
      stopPolling();
      if (restorePanel.value.active) {
        restorePanel.value.error = 'The portal paused while restore was finishing. Refresh this page and log in again to confirm the result.';
      } else {
        error.value = 'The portal paused while restore was finishing. Refresh this page and log in again to confirm the result.';
      }
    }
  }, 1000);
}

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

async function saveSettings() {
  saving.value = true;
  notice.value = '';
  error.value = '';
  try {
    applyOverview(await saveBackupConfig({ ...form }));
    notice.value = `Backup location saved: ${currentPath.value || form.backup_path}`;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not save backup settings.';
  } finally {
    saving.value = false;
  }
}

async function createNow() {
  notice.value = '';
  error.value = '';
  try {
    job.value = await createBackup(format.value);
    startPolling();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not start the backup.';
  }
}

async function restoreListed(name) {
  restoreName.value = name;
  restoreConfirm.value = '';
}

async function confirmRestore() {
  if (restoreConfirm.value !== 'RESTORE') {
    error.value = 'Type RESTORE to confirm that current data will be overwritten.';
    return;
  }
  notice.value = '';
  error.value = '';
  try {
    job.value = await restoreBackup({ name: restoreName.value, confirm: 'RESTORE' });
    restoreName.value = '';
    startPolling();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not start the restore.';
  }
}

async function onRestoreFile(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  if (uploadConfirm.value !== 'RESTORE') {
    error.value = 'Type RESTORE before choosing a backup file.';
    return;
  }
  const formData = new FormData();
  formData.append('file', file);
  formData.append('confirm', 'RESTORE');
  notice.value = '';
  error.value = '';
  beginUploadRestore();
  try {
    job.value = await restoreBackupFile(formData, (event) => {
      if (!event.total) return;
      const uploaded = Math.round((event.loaded / event.total) * 12);
      restorePanel.value.percent = Math.max(restorePanel.value.percent, Math.min(12, uploaded));
      restorePanel.value.label = 'Uploading backup file...';
    });
    uploadConfirm.value = '';
    restorePanel.value.percent = Math.max(restorePanel.value.percent, Number(job.value.progress) || 15);
    restorePanel.value.label = job.value.progress_label || 'Starting restore...';
    startPolling();
  } catch (e) {
    restorePanel.value.active = true;
    restorePanel.value.error = e.response?.data?.detail || 'Could not restore that file.';
    restorePanel.value.label = '';
  }
}

async function removeBackup(name) {
  if (!confirm(`Delete backup ${name}?`)) return;
  notice.value = '';
  error.value = '';
  try {
    applyOverview(await deleteBackup(name));
    notice.value = 'Backup deleted.';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not delete that backup.';
  }
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

async function download(name) {
  error.value = '';
  try {
    saveBlob(await downloadBackup(name), name);
  } catch (e) {
    error.value = 'Could not download that backup.';
  }
}

async function exportKeys() {
  error.value = '';
  notice.value = '';
  try {
    const blob = await exportBackupKeys({ passphrase: exportPass.value, confirm: exportConfirm.value });
    saveBlob(blob, 'fbr_backup_keys.fbrkeys');
    notice.value = 'Keys exported. Store this file securely.';
    exportPass.value = '';
    exportConfirm.value = '';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not export encryption keys.';
  }
}

async function onImportKeys(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  const formData = new FormData();
  formData.append('file', file);
  formData.append('passphrase', importPass.value);
  error.value = '';
  notice.value = '';
  try {
    applyOverview(await importBackupKeys(formData));
    notice.value = 'Keys imported.';
    importPass.value = '';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not import encryption keys.';
  }
}

async function openBrowser(startPath) {
  browserOpen.value = true;
  browserError.value = '';
  await loadFolders(startPath || form.backup_path || '');
}

async function loadFolders(path) {
  browserLoading.value = true;
  browserError.value = '';
  try {
    const data = await listBackupFolders(path);
    browserPath.value = data.path || '';
    browserParent.value = data.parent || '';
    browserFolders.value = data.folders || [];
    browserDrives.value = data.drives || [];
  } catch (e) {
    browserError.value = e.response?.data?.detail || 'Could not open that folder.';
    if (path) {
      try {
        const data = await listBackupFolders('');
        browserPath.value = data.path || '';
        browserParent.value = data.parent || '';
        browserFolders.value = data.folders || [];
        browserDrives.value = data.drives || [];
      } catch (inner) {
        browserError.value = inner.response?.data?.detail || browserError.value;
      }
    }
  } finally {
    browserLoading.value = false;
  }
}

function useBrowsedFolder() {
  if (!browserPath.value) {
    browserError.value = 'Open a folder before using it as the backup location.';
    return;
  }
  form.backup_path = browserPath.value;
  browserOpen.value = false;
}

function useDefaultLocation() {
  if (defaultPath.value) form.backup_path = defaultPath.value;
}

onMounted(async () => {
  await load();
  if (job.value.busy) startPolling();
  else if (job.value.action === 'restore' && job.value.source === 'upload') syncRestorePanel(job.value);
  else if (job.value.error) error.value = job.value.error;
  else if (job.value.message) notice.value = job.value.message;
});
onUnmounted(stopPolling);
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-database mr-3"></i>Professional Backup
      </h1>
      <p class="text-gray-600">Create encrypted backups of the shared database and restore them if data is lost. These backups use the same folder and format as the desktop Backup & Maintenance screen.</p>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>
    <div v-if="job.busy && job.action !== 'restore'" class="mb-4 px-4 py-3 bg-blue-50 border border-blue-200 text-blue-800 rounded-lg text-sm">
      Creating backup...
    </div>
    <div v-else-if="job.busy && job.action === 'restore' && job.source !== 'upload'" class="mb-4 px-4 py-3 bg-blue-50 border border-blue-200 text-blue-800 rounded-lg text-sm">
      Restoring database...
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="space-y-6">
      <section class="bg-white rounded-xl p-6 card-shadow">
        <div class="flex flex-col lg:flex-row lg:items-end gap-3">
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Backup Format</label>
            <select v-model="format" class="border rounded-lg px-3 py-2" :disabled="!canManage || job.busy">
              <option value="enc">Encrypted (.enc)</option>
              <option value="zip">Unencrypted (.zip)</option>
              <option value="sql">SQL (.sql)</option>
            </select>
          </div>
          <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg bg-green-600 text-white font-semibold" :disabled="job.busy" @click="createNow">
            Create Backup Now
          </button>
        </div>
        <p class="text-sm text-gray-500 mt-3">Current database: {{ database || 'unknown' }}. A restore first saves a safety backup of the current data.</p>
      </section>

      <section class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Configuration & Scheduled Backups</h2>
        <div class="grid md:grid-cols-2 gap-4">
          <div class="md:col-span-2">
            <label class="block text-sm font-semibold text-gray-700 mb-1">Custom Backup Location</label>
            <div class="flex flex-col md:flex-row gap-2">
              <input v-model="form.backup_path" class="w-full border rounded-lg px-3 py-2" placeholder="D:\Backups\BikeZone" :disabled="!canManage" />
              <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg border whitespace-nowrap" @click="openBrowser(form.backup_path)">Browse</button>
              <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg border whitespace-nowrap" @click="useDefaultLocation">Use Default</button>
            </div>
            <p class="text-sm text-gray-500 mt-2">Saved location: {{ currentPath || 'not set' }}. New backups are written to this folder on the computer running the portal. Existing files stay in the previous folder.</p>
            <p class="text-sm text-gray-500">Default location: {{ defaultPath || '-' }}</p>
          </div>
          <label class="flex items-center gap-2 md:col-span-2 font-semibold">
            <input v-model="form.auto_backup" type="checkbox" :disabled="!canManage" />
            Enable Scheduled Backups
          </label>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Interval</label>
            <select v-model="form.interval" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage">
              <option value="hourly">hourly</option>
              <option value="daily">daily</option>
              <option value="weekly">weekly</option>
              <option value="monthly">monthly</option>
            </select>
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Time (HH:MM)</label>
            <input v-model="form.backup_time" class="w-full border rounded-lg px-3 py-2" placeholder="00:00" :disabled="!canManage" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Retention (Days)</label>
            <input v-model.number="form.retention_days" type="number" min="1" max="365" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
          </div>
          <label class="flex items-center gap-2 font-semibold">
            <input v-model="form.encrypt" type="checkbox" :disabled="!canManage" />
            Encrypt scheduled backups
          </label>
        </div>
        <p class="text-sm text-gray-500 mt-4">
          Encryption:
          <span v-if="!encryption.encrypt">disabled</span>
          <span v-else>Active Key ID: {{ encryption.active_key_id || '-' }} | Keys: {{ encryption.key_count }}</span>
        </p>
        <button v-if="canManage" type="button" class="mt-4 px-4 py-2 rounded-lg bg-blue-600 text-white" :disabled="saving" @click="saveSettings">
          {{ saving ? 'Saving...' : 'Save Backup Settings' }}
        </button>
      </section>

      <section class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Recent Backups History</h2>
        <div class="overflow-x-auto">
          <table class="min-w-full text-sm">
            <thead>
              <tr class="text-left text-gray-500 border-b">
                <th class="py-2 pr-3">Date</th>
                <th class="py-2 pr-3">File Name</th>
                <th class="py-2 pr-3">Size (MB)</th>
                <th class="py-2 pr-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!paged.length">
                <td colspan="4" class="py-6 text-gray-500">No professional backups yet.</td>
              </tr>
              <tr v-for="row in paged" :key="row.name" class="border-b">
                <td class="py-2 pr-3">{{ row.date }}</td>
                <td class="py-2 pr-3">{{ row.name }}</td>
                <td class="py-2 pr-3">{{ Number(row.size_mb).toFixed(2) }} MB</td>
                <td class="py-2 pr-3">
                  <div class="flex flex-wrap gap-2">
                    <button type="button" class="text-blue-600" @click="download(row.name)">Download</button>
                    <button v-if="canManage" type="button" class="text-blue-600" :disabled="job.busy" @click="restoreListed(row.name)">Restore</button>
                    <button v-if="canManage" type="button" class="text-red-600" :disabled="job.busy" @click="removeBackup(row.name)">Delete</button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <TablePagination
          class="mt-4"
          :page="page"
          :page-size="pageSize"
          :total="backups.length"
          @update:page="page = $event"
          @update:page-size="pageSize = $event; page = 1"
        />
      </section>

      <section v-if="canManage" class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-2">Restore from File</h2>
        <p class="text-sm text-gray-600 mb-3">This overwrites the current database. Type RESTORE, then choose a .enc, .zip, or .sql file.</p>
        <input v-model="uploadConfirm" class="border rounded-lg px-3 py-2 mr-3" placeholder="Type RESTORE" :disabled="job.busy || restorePanel.active && !restorePanel.done && !restorePanel.error" />
        <label class="inline-block px-4 py-2 rounded-lg border cursor-pointer" :class="{ 'opacity-50 pointer-events-none': job.busy }">
          Restore from File
          <input type="file" class="hidden" accept=".enc,.zip,.sql" :disabled="job.busy" @change="onRestoreFile" />
        </label>
        <div v-if="restorePanel.active && !restorePanel.done && !restorePanel.error" class="mt-4">
          <div class="flex items-center justify-between text-sm text-gray-700 mb-1">
            <span>{{ restorePanel.label || 'Restoring database...' }}</span>
            <span class="font-semibold">{{ restorePanel.percent }}%</span>
          </div>
          <div class="w-full h-3 bg-gray-200 rounded-full overflow-hidden">
            <div class="h-3 bg-blue-600 rounded-full transition-all duration-300" :style="{ width: restorePanel.percent + '%' }"></div>
          </div>
        </div>
        <div v-if="restorePanel.done" class="mt-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm flex items-start justify-between gap-3">
          <div>
            <p class="font-semibold">Done</p>
            <p class="mt-1">{{ restorePanel.doneMessage }}</p>
          </div>
          <button type="button" class="px-3 py-1 rounded-lg border border-green-300 bg-white text-green-800 whitespace-nowrap" @click="closeRestorePanel">Close</button>
        </div>
        <div v-if="restorePanel.error" class="mt-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm flex items-start justify-between gap-3">
          <p>{{ restorePanel.error }}</p>
          <button type="button" class="px-3 py-1 rounded-lg border border-red-300 bg-white text-red-700 whitespace-nowrap" @click="closeRestorePanel">Close</button>
        </div>
      </section>

      <section v-if="canManage" class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Encryption Keys</h2>
        <div class="grid md:grid-cols-2 gap-4 mb-4">
          <input v-model="exportPass" type="password" class="border rounded-lg px-3 py-2" placeholder="Export passphrase" />
          <input v-model="exportConfirm" type="password" class="border rounded-lg px-3 py-2" placeholder="Confirm passphrase" />
        </div>
        <button type="button" class="px-4 py-2 rounded-lg border mr-3" @click="exportKeys">Export Keys</button>
        <div class="mt-4 flex flex-col md:flex-row gap-3">
          <input v-model="importPass" type="password" class="border rounded-lg px-3 py-2" placeholder="Import passphrase" />
          <label class="px-4 py-2 rounded-lg border cursor-pointer text-center">
            Import Keys
            <input type="file" class="hidden" accept=".fbrkeys" @change="onImportKeys" />
          </label>
        </div>
      </section>
    </div>

    <div v-if="browserOpen" class="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
      <div class="bg-white rounded-xl p-6 max-w-2xl w-full">
        <h2 class="text-xl font-bold text-gray-800 mb-2">Choose Backup Folder</h2>
        <p class="text-sm text-gray-600 mb-3">{{ browserPath || 'Select a drive, then open the folder where backups should be saved.' }}</p>
        <div v-if="browserError" class="mb-3 px-3 py-2 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ browserError }}</div>
        <div class="flex flex-wrap gap-2 mb-3">
          <button type="button" class="px-3 py-1 rounded-lg border" @click="loadFolders('')">Drives</button>
          <button type="button" class="px-3 py-1 rounded-lg border" :disabled="!browserParent" @click="loadFolders(browserParent)">Up</button>
          <button v-for="drive in browserDrives" :key="drive" type="button" class="px-3 py-1 rounded-lg border" @click="loadFolders(drive)">{{ drive }}</button>
        </div>
        <div class="border rounded-lg max-h-72 overflow-y-auto">
          <p v-if="browserLoading" class="p-4 text-sm text-gray-500">Loading folders...</p>
          <p v-else-if="!browserFolders.length" class="p-4 text-sm text-gray-500">No folders here. You can still use this location.</p>
          <button
            v-for="folder in browserFolders"
            :key="folder.path"
            type="button"
            class="w-full text-left px-4 py-2 border-b hover:bg-gray-50"
            @click="loadFolders(folder.path)"
          >
            {{ folder.name }}
          </button>
        </div>
        <div class="flex justify-end gap-3 mt-4">
          <button type="button" class="px-4 py-2 rounded-lg border" @click="browserOpen = false">Cancel</button>
          <button type="button" class="px-4 py-2 rounded-lg bg-blue-600 text-white" :disabled="!browserPath" @click="useBrowsedFolder">Use This Folder</button>
        </div>
      </div>
    </div>

    <div v-if="restoreName" class="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
      <div class="bg-white rounded-xl p-6 max-w-lg w-full">
        <h2 class="text-xl font-bold text-gray-800 mb-2">Confirm Restore</h2>
        <p class="text-sm text-gray-700 mb-4">This will overwrite all current database data with <strong>{{ restoreName }}</strong>. A safety backup is created first. Type RESTORE to continue.</p>
        <input v-model="restoreConfirm" class="w-full border rounded-lg px-3 py-2 mb-4" placeholder="Type RESTORE" />
        <div class="flex justify-end gap-3">
          <button type="button" class="px-4 py-2 rounded-lg border" @click="restoreName = ''">Cancel</button>
          <button type="button" class="px-4 py-2 rounded-lg bg-red-600 text-white" @click="confirmRestore">Restore</button>
        </div>
      </div>
    </div>
  </div>
</template>
