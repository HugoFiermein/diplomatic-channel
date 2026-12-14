#pragma once
#include "native_checked_threads.h"

#if !defined(_M_X64) && !defined(__x86_64__)
#error IP commit component requires x64 CONTEXT
#endif

/* Source-only commit component: no patch writer, trampoline builder or runtime permission.
   Receipts/mappings are caller-supplied observations, not authenticated engine evidence. */
#define DC_REQUIRED_PATCHES 4
#define DC_IP_MAP_LIMIT 400

enum DC_IP_STATE {
    DC_IP_NEW, DC_IP_COMMIT_HELD, DC_IP_REJECTED_HELD,
    DC_IP_ATTEMPTED_HELD, DC_IP_FAILED_HELD, DC_IP_COMMITTED_HELD
};
typedef struct DC_PATCH_RECEIPT {
    unsigned slot;
    BOOL patched, protection_restored, cache_flushed;
} DC_PATCH_RECEIPT;
typedef struct DC_IP_MAPPING {
    DWORD64 old_ip, new_ip;
} DC_IP_MAPPING;

/* Accept once, hold ordinary release before inspecting receipts, preflight ALL mappings,
   then issue checked SetThreadContext calls on retained handles. No rollback or resume. */
static BOOL dc_commit_ips_impl(DC_THREAD_BATCH* batch, const DC_PATCH_RECEIPT* receipts, unsigned receipt_count,
                               const DC_IP_MAPPING* mappings, unsigned mapping_count, BOOL producer_held) {
    DWORD64 destinations[DC_THREAD_LIMIT];
    unsigned i, j;
    if (batch->phase != DC_THREADS_PREPARED || batch->error != DC_THREAD_NONE || batch->cleanup_errors ||
        batch->ip_state != DC_IP_NEW || (batch->release_held && !producer_held)) return FALSE;
    batch->release_held = TRUE;
    batch->ip_state = DC_IP_COMMIT_HELD;
    if (!batch->context_write_access || batch->snapshot || batch->count > DC_THREAD_LIMIT ||
        !receipts || receipt_count != DC_REQUIRED_PATCHES || mapping_count > DC_IP_MAP_LIMIT ||
        (mapping_count && !mappings)) goto rejected;
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
        if (receipts[i].slot != i + 1 || !receipts[i].patched ||
            !receipts[i].protection_restored || !receipts[i].cache_flushed) goto rejected;
    }
    for (i = 0; i < mapping_count; ++i) {
        if (!mappings[i].old_ip || !mappings[i].new_ip) goto rejected;
        for (j = 0; j < i; ++j) {
            if (mappings[j].old_ip == mappings[i].old_ip || mappings[j].new_ip == mappings[i].new_ip)
                goto rejected;
        }
    }
    for (i = 0; i < batch->count; ++i) {
        const DC_THREAD_ENTRY* peer = &batch->entries[i];
        if (!peer->handle || !peer->suspended || peer->resume_attempted || peer->close_attempted ||
            !peer->context.Rip || (peer->context.ContextFlags & CONTEXT_CONTROL) != CONTEXT_CONTROL) goto rejected;
        for (j = 0; j < i; ++j)
            if (peer->handle == batch->entries[j].handle || peer->id == batch->entries[j].id) goto rejected;
        destinations[i] = peer->context.Rip;
        for (j = 0; j < mapping_count; ++j) {
            if (peer->context.Rip == mappings[j].old_ip) destinations[i] = mappings[j].new_ip;
        }
    }
    for (i = 0; i < batch->count; ++i) {
        CONTEXT desired;
        if (destinations[i] == batch->entries[i].context.Rip) continue;
        desired = batch->entries[i].context;
        desired.ContextFlags = CONTEXT_CONTROL;
        desired.Rip = destinations[i];
        batch->ip_state = DC_IP_ATTEMPTED_HELD;
        ++batch->ip_attempts;
        if (!SetThreadContext(batch->entries[i].handle, &desired)) {
            batch->ip_state = DC_IP_FAILED_HELD;
            return FALSE;
        }
        ++batch->ip_confirmed;
    }
    batch->ip_state = DC_IP_COMMITTED_HELD;
    return TRUE;
rejected:
    batch->ip_state = DC_IP_REJECTED_HELD;
    return FALSE;
}

/* Bare-receipt entry remains for isolated gate tests, not a runtime installer. */
static BOOL dc_commit_ips(DC_THREAD_BATCH* batch, const DC_PATCH_RECEIPT* receipts, unsigned receipt_count,
                          const DC_IP_MAPPING* mappings, unsigned mapping_count) {
    return dc_commit_ips_impl(batch, receipts, receipt_count, mappings, mapping_count, FALSE);
}
