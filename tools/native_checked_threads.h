#pragma once
#include <windows.h>
#include <tlhelp32.h>

/* Single-caller preparation component, not an installer or permission to patch.
   A prepared snapshot does NOT exclude new threads or prove engine quiescence.
   Currently compiled only with fixture Win32 substitutions, not linked to a DLL. */
#define DC_THREAD_LIMIT 400

enum DC_THREAD_PHASE {
    DC_THREADS_NEW, DC_THREADS_PREPARING, DC_THREADS_PREPARED,
    DC_THREADS_RELEASED, DC_THREADS_RETAINED
};
enum DC_THREAD_ERROR {
    DC_THREAD_NONE, DC_THREAD_ENUM, DC_THREAD_CAPACITY, DC_THREAD_DUPLICATE,
    DC_THREAD_OPEN, DC_THREAD_SUSPEND, DC_THREAD_CONTEXT
};
enum DC_THREAD_CLEANUP {
    DC_THREAD_RESUME_FAILED = 1, DC_THREAD_CLOSE_FAILED = 2,
    DC_THREAD_SNAPSHOT_CLOSE_FAILED = 4, DC_THREAD_RESUME_ANOMALY = 8
};
typedef struct DC_THREAD_ENTRY {
    DWORD id;
    HANDLE handle;
    CONTEXT context;
    BOOL suspended, resume_attempted, close_attempted;
} DC_THREAD_ENTRY;
typedef struct DC_THREAD_BATCH {
    enum DC_THREAD_PHASE phase;
    enum DC_THREAD_ERROR error;
    unsigned cleanup_errors, count;
    HANDLE snapshot;
    BOOL snapshot_close_attempted;
    BOOL context_write_access, release_held;
    unsigned ip_state, ip_attempts, ip_confirmed;
    void* patch_owner;
    DC_THREAD_ENTRY entries[DC_THREAD_LIMIT];
} DC_THREAD_BATCH;

static BOOL dc_close_snapshot(DC_THREAD_BATCH* batch) {
    if (batch->snapshot && batch->snapshot != INVALID_HANDLE_VALUE && !batch->snapshot_close_attempted) {
        batch->snapshot_close_attempted = TRUE;
        if (CloseHandle(batch->snapshot)) batch->snapshot = NULL;
        else batch->cleanup_errors |= DC_THREAD_SNAPSHOT_CLOSE_FAILED;
    }
    return !(batch->cleanup_errors & DC_THREAD_SNAPSHOT_CLOSE_FAILED);
}

/* A failed resume/close is retained and never automatically retried.
   This is accounting, not proof that an OS operation with unknown outcome had no effect. */
static BOOL dc_release_threads(DC_THREAD_BATCH* batch) {
    unsigned i;
    if (batch->phase == DC_THREADS_NEW || batch->release_held) return FALSE;
    for (i = 0; i < batch->count; ++i) {
        DC_THREAD_ENTRY* entry = &batch->entries[i];
        if (!entry->handle) continue;
        if (entry->suspended && !entry->resume_attempted) {
            DWORD previous_count;
            entry->resume_attempted = TRUE;
            previous_count = ResumeThread(entry->handle);
            if (previous_count == (DWORD)-1)
                batch->cleanup_errors |= DC_THREAD_RESUME_FAILED;
            else if (previous_count == 0)
                batch->cleanup_errors |= DC_THREAD_RESUME_ANOMALY;
            else entry->suspended = FALSE;
        }
        if (!entry->suspended && !entry->close_attempted) {
            entry->close_attempted = TRUE;
            if (CloseHandle(entry->handle)) entry->handle = NULL;
            else batch->cleanup_errors |= DC_THREAD_CLOSE_FAILED;
        }
    }
    dc_close_snapshot(batch);
    batch->phase = batch->cleanup_errors ? DC_THREADS_RETAINED : DC_THREADS_RELEASED;
    return batch->cleanup_errors == 0;
}

static BOOL dc_fail_preparation(DC_THREAD_BATCH* batch, enum DC_THREAD_ERROR error) {
    batch->error = error;
    dc_release_threads(batch);
    return FALSE;
}

/* Zero-initialize a fresh batch before its only preparation attempt. No IP writes. */
static BOOL dc_prepare_threads_impl(DC_THREAD_BATCH* batch, BOOL with_ip_access) {
    THREADENTRY32 entry;
    BOOL present;
    unsigned i;
    const DWORD process_id = GetCurrentProcessId();
    const DWORD own_id = GetCurrentThreadId();
    if (batch->phase != DC_THREADS_NEW) return FALSE;
    batch->phase = DC_THREADS_PREPARING;
    batch->context_write_access = with_ip_access;
    batch->snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
    if (batch->snapshot == INVALID_HANDLE_VALUE)
        return dc_fail_preparation(batch, DC_THREAD_ENUM);
    entry.dwSize = sizeof(entry);
    present = Thread32First(batch->snapshot, &entry);
    while (present) {
        if (entry.dwSize < FIELD_OFFSET(THREADENTRY32, th32OwnerProcessID) + sizeof(DWORD))
            return dc_fail_preparation(batch, DC_THREAD_ENUM);
        if (entry.th32OwnerProcessID == process_id && entry.th32ThreadID != own_id) {
            if (batch->count == DC_THREAD_LIMIT)
                return dc_fail_preparation(batch, DC_THREAD_CAPACITY);
            for (i = 0; i < batch->count; ++i)
                if (batch->entries[i].id == entry.th32ThreadID)
                    return dc_fail_preparation(batch, DC_THREAD_DUPLICATE);
            batch->entries[batch->count++].id = entry.th32ThreadID;
        }
        entry.dwSize = sizeof(entry);
        present = Thread32Next(batch->snapshot, &entry);
    }
    if (GetLastError() != ERROR_NO_MORE_FILES)
        return dc_fail_preparation(batch, DC_THREAD_ENUM);
    if (!dc_close_snapshot(batch)) return dc_fail_preparation(batch, DC_THREAD_ENUM);
    for (i = 0; i < batch->count; ++i) {
        DWORD access = THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT;
        DC_THREAD_ENTRY* peer = &batch->entries[i];
        if (with_ip_access) access |= THREAD_SET_CONTEXT;
        peer->handle = OpenThread(access, FALSE, peer->id);
        if (!peer->handle) return dc_fail_preparation(batch, DC_THREAD_OPEN);
        if (SuspendThread(peer->handle) == (DWORD)-1)
            return dc_fail_preparation(batch, DC_THREAD_SUSPEND);
        peer->suspended = TRUE;
        peer->context.ContextFlags = CONTEXT_CONTROL;
        if (!GetThreadContext(peer->handle, &peer->context))
            return dc_fail_preparation(batch, DC_THREAD_CONTEXT);
    }
    batch->phase = DC_THREADS_PREPARED;
    return TRUE;
}

static BOOL dc_prepare_threads(DC_THREAD_BATCH* batch) {
    return dc_prepare_threads_impl(batch, FALSE);
}

/* Explicit opt-in for the separate source-only IP-commit component. */
static BOOL dc_prepare_ip_threads(DC_THREAD_BATCH* batch) {
    return dc_prepare_threads_impl(batch, TRUE);
}
