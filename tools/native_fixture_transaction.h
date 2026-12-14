#pragma once
#if !defined(DC_FIXTURE_AUDIT) || DC_FIXTURE_AUDIT != 1
#error Fixture audit is a test-only component, not native finalization
#endif
#include "native_patch_receipts.h"

/* One-shot audit of owned fixture data. Never unlocks a batch or calls Win32.
   Captured data is logically write-once, not protected against a malicious caller. */
enum DC_FIXTURE_PHASE { DC_FIXTURE_NEW, DC_FIXTURE_CAPTURED, DC_FIXTURE_FINALIZED, DC_FIXTURE_CAPTURE_REJECTED };
enum DC_FIXTURE_OUTCOME { DC_FIXTURE_NONE, DC_FIXTURE_VERIFIED, DC_FIXTURE_FAILED, DC_FIXTURE_UNKNOWN, DC_FIXTURE_REJECTED };
typedef struct DC_FIXTURE_OBSERVATION {
    DWORD id;
    HANDLE handle;
    CONTEXT context;
} DC_FIXTURE_OBSERVATION;
typedef struct DC_FIXTURE_CONTROL {
    DWORD id;
    HANDLE handle;
    DWORD64 rip, rsp;
    DWORD flags, context_flags;
    WORD cs, ss;
} DC_FIXTURE_CONTROL;
typedef struct DC_FIXTURE_TRANSACTION {
    enum DC_FIXTURE_PHASE phase;
    enum DC_FIXTURE_OUTCOME outcome;
    const DC_THREAD_BATCH* batch;
    const DC_PATCH_RESULT* result;
    unsigned peer_count, changed_mask, unexpected_mask, scanned_mask;
    BOOL shared_page_geometry;
    BYTE* targets[DC_REQUIRED_PATCHES];
    BYTE before[DC_REQUIRED_PATCHES][DC_PATCH_SIZE], after[DC_REQUIRED_PATCHES][DC_PATCH_SIZE];
    DC_FIXTURE_CONTROL peers[DC_THREAD_LIMIT];
    DWORD64 desired[DC_THREAD_LIMIT];
} DC_FIXTURE_TRANSACTION;

static BOOL dc_fixture_runtime_allowed(void) { return FALSE; }

static BOOL dc_capture_fixture(DC_FIXTURE_TRANSACTION* tx, const DC_THREAD_BATCH* batch, const DC_PATCH_RESULT* result,
                               const DC_PATCH_SPEC* specs, unsigned count,
                               const DC_IP_MAPPING* mappings, unsigned mapping_count) {
    unsigned i, j;
    if (tx->phase != DC_FIXTURE_NEW) return FALSE;
    tx->phase = DC_FIXTURE_CAPTURE_REJECTED;
    tx->outcome = DC_FIXTURE_NONE;
    tx->changed_mask = tx->unexpected_mask = tx->scanned_mask = 0;
    tx->shared_page_geometry = FALSE;
    if (!batch || !result || !specs || count != DC_REQUIRED_PATCHES || mapping_count > DC_IP_MAP_LIMIT ||
        (mapping_count && !mappings) || batch->phase != DC_THREADS_PREPARED || batch->error != DC_THREAD_NONE ||
        batch->cleanup_errors || batch->ip_state != DC_IP_NEW || batch->count > DC_THREAD_LIMIT ||
        batch->release_held || batch->patch_owner || result->state != DC_PATCH_NEW || result->owner ||
        !batch->context_write_access) return FALSE;
    for (i = 0; i < mapping_count; ++i) {
        if (!mappings[i].old_ip || !mappings[i].new_ip) return FALSE;
        for (j = 0; j < i; ++j)
            if (mappings[j].old_ip == mappings[i].old_ip || mappings[j].new_ip == mappings[i].new_ip) return FALSE;
    }
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
        UINT_PTR base = (UINT_PTR)specs[i].storage;
        if (!base || specs[i].storage_size < DC_PATCH_SIZE || specs[i].storage_size > DC_PATCH_STORAGE_LIMIT ||
            specs[i].offset > specs[i].storage_size - DC_PATCH_SIZE || base > (UINT_PTR)-1 - specs[i].storage_size) return FALSE;
        tx->targets[i] = specs[i].storage + specs[i].offset;
        for (j = 0; j < i; ++j) {
            UINT_PTR a = (UINT_PTR)tx->targets[i], b = (UINT_PTR)tx->targets[j];
            if (a < b + DC_PATCH_SIZE && b < a + DC_PATCH_SIZE) return FALSE;
            /* Nominal 4K geometry only, not a query of actual page ownership/protection. */
            if (a / 4096 <= (b + DC_PATCH_SIZE - 1) / 4096 && b / 4096 <= (a + DC_PATCH_SIZE - 1) / 4096)
                tx->shared_page_geometry = TRUE;
        }
        if (memcmp(tx->targets[i], specs[i].expected, DC_PATCH_SIZE) != 0) return FALSE;
        memcpy(tx->before[i], specs[i].expected, DC_PATCH_SIZE);
        memcpy(tx->after[i], specs[i].replacement, DC_PATCH_SIZE);
    }
    for (i = 0; i < batch->count; ++i) {
        const DC_THREAD_ENTRY* peer = &batch->entries[i];
        DC_FIXTURE_CONTROL* saved = &tx->peers[i];
        if (!peer->handle || !peer->suspended || peer->resume_attempted || peer->close_attempted) return FALSE;
        saved->id = peer->id;
        saved->handle = peer->handle;
        saved->rip = peer->context.Rip;
        saved->rsp = peer->context.Rsp;
        saved->flags = peer->context.EFlags;
        saved->context_flags = peer->context.ContextFlags;
        saved->cs = peer->context.SegCs;
        saved->ss = peer->context.SegSs;
        tx->desired[i] = saved->rip;
        for (j = 0; j < mapping_count; ++j)
            if (saved->rip == mappings[j].old_ip) tx->desired[i] = mappings[j].new_ip;
    }
    tx->batch = batch;
    tx->result = result;
    tx->peer_count = batch->count;
    tx->phase = DC_FIXTURE_CAPTURED;
    return TRUE;
}

/* Finalizes only this audit record. Even VERIFIED leaves all native obligations held. */
static BOOL dc_finalize_fixture(DC_FIXTURE_TRANSACTION* tx, const DC_THREAD_BATCH* batch, const DC_PATCH_RESULT* result,
                                const DC_FIXTURE_OBSERVATION* observed, unsigned count) {
    unsigned i, matches = 0;
    BOOL rejected, failed, complete;
    BOOL before_matches[DC_REQUIRED_PATCHES], after_matches[DC_REQUIRED_PATCHES];
    if (tx->phase != DC_FIXTURE_CAPTURED) return FALSE;
    tx->phase = DC_FIXTURE_FINALIZED;
    tx->outcome = DC_FIXTURE_REJECTED;
    if (batch != tx->batch || result != tx->result || count != tx->peer_count || (count && !observed) ||
        result->owner != batch || batch->patch_owner != result) return TRUE;
    tx->outcome = DC_FIXTURE_UNKNOWN;
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
        before_matches[i] = memcmp(tx->targets[i], tx->before[i], DC_PATCH_SIZE) == 0;
        after_matches[i] = memcmp(tx->targets[i], tx->after[i], DC_PATCH_SIZE) == 0;
        if (after_matches[i] && !before_matches[i]) tx->changed_mask |= 1u << i;
        if (!before_matches[i] && !after_matches[i]) tx->unexpected_mask |= 1u << i;
        tx->scanned_mask |= 1u << i;
    }
    if (!batch->release_held || batch->phase != DC_THREADS_PREPARED || batch->count != tx->peer_count ||
        batch->cleanup_errors) return TRUE;
    rejected = result->state == DC_PATCH_REJECTED_HELD;
    failed = result->state == DC_PATCH_FAILED_HELD;
    complete = result->state == DC_PATCH_COMPLETE_HELD;
    if ((!rejected && !failed && !complete) || result->attempts > DC_REQUIRED_PATCHES ||
        (rejected && result->attempts != 0) || (failed && result->attempts == 0) ||
        (complete && result->attempts != DC_REQUIRED_PATCHES)) return TRUE;
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
        const DC_PATCH_RECEIPT* receipt = &result->receipts[i];
        BOOL before = before_matches[i];
        BOOL after = after_matches[i];
        if (rejected) {
            if (receipt->slot || receipt->patched || receipt->protection_restored || receipt->cache_flushed || !before) return TRUE;
        } else {
            BOOL confirmed = receipt->patched && receipt->protection_restored && receipt->cache_flushed;
            if (receipt->slot != i + 1 || (complete && !confirmed) ||
                (failed && i + 1 < result->attempts && !confirmed) ||
                (failed && i + 1 == result->attempts && confirmed) ||
                (i >= result->attempts && (receipt->patched || receipt->protection_restored || receipt->cache_flushed)) ||
                (receipt->patched ? !after : !before)) return TRUE;
        }
    }
    if (tx->unexpected_mask) return TRUE;
    for (i = 0; i < count; ++i) {
        const DC_FIXTURE_CONTROL* saved = &tx->peers[i];
        const DC_THREAD_ENTRY* peer = &batch->entries[i];
        const DC_FIXTURE_OBSERVATION* current = &observed[i];
        const CONTEXT* ctx = &current->context;
        if (peer->id != saved->id || peer->handle != saved->handle || peer->resume_attempted || peer->close_attempted ||
            !peer->suspended || peer->context.Rip != saved->rip || peer->context.Rsp != saved->rsp ||
            peer->context.EFlags != saved->flags || peer->context.ContextFlags != saved->context_flags ||
            peer->context.SegCs != saved->cs || peer->context.SegSs != saved->ss ||
            current->id != saved->id || current->handle != saved->handle || ctx->Rsp != saved->rsp ||
            ctx->EFlags != saved->flags || ctx->SegCs != saved->cs || ctx->SegSs != saved->ss ||
            ctx->ContextFlags != saved->context_flags) return TRUE;
        if (tx->desired[i] != saved->rip) ++matches;
        if (complete && batch->ip_state == DC_IP_COMMITTED_HELD) {
            if (ctx->Rip != tx->desired[i]) return TRUE;
        } else if (ctx->Rip != saved->rip) return TRUE;
    }
    if (complete && batch->ip_state == DC_IP_COMMITTED_HELD &&
        batch->ip_attempts == matches && batch->ip_confirmed == matches) tx->outcome = DC_FIXTURE_VERIFIED;
    else if ((rejected || failed || batch->ip_state == DC_IP_REJECTED_HELD) &&
             batch->ip_attempts == 0 && batch->ip_confirmed == 0) tx->outcome = DC_FIXTURE_FAILED;
    return TRUE;
}
