#pragma once
#include "native_checked_ip_commit.h"
#include <string.h>

/* Owned-storage source-only patch/receipt component. All API calls are fixture
   substitutes in the harness. No executable bytes are run or DLL backend linked.
   Storage validity/lifetime, disjointness from batch/result/spec objects, and
   replacement semantics remain caller obligations. */
#define DC_PATCH_SIZE 5
#define DC_PATCH_STORAGE_LIMIT 4096

enum DC_PATCH_STATE {
    DC_PATCH_NEW, DC_PATCH_PREFLIGHT_HELD, DC_PATCH_REJECTED_HELD,
    DC_PATCH_WRITING_HELD, DC_PATCH_FAILED_HELD, DC_PATCH_COMPLETE_HELD
};
typedef struct DC_PATCH_SPEC {
    BYTE* storage;
    SIZE_T storage_size, offset;
    BYTE expected[DC_PATCH_SIZE], replacement[DC_PATCH_SIZE];
} DC_PATCH_SPEC;
typedef struct DC_PATCH_RESULT {
    enum DC_PATCH_STATE state;
    DC_THREAD_BATCH* owner;
    unsigned attempts;
    DC_PATCH_RECEIPT receipts[DC_REQUIRED_PATCHES];
} DC_PATCH_RESULT;

/* One attempt. Full byte/range/overlap preflight before any protection/write call.
   Failure retains release-held; no rollback, repeated operations or automatic resume. */
static BOOL dc_produce_patches(DC_THREAD_BATCH* batch, const DC_PATCH_SPEC* specs, unsigned count,
                               DC_PATCH_RESULT* result) {
    BYTE* targets[DC_REQUIRED_PATCHES];
    unsigned i, j;
    if (!result || result->state != DC_PATCH_NEW || batch->phase != DC_THREADS_PREPARED ||
        batch->error != DC_THREAD_NONE || batch->cleanup_errors || batch->release_held || batch->patch_owner ||
        batch->ip_state != DC_IP_NEW || !batch->context_write_access) return FALSE;
    batch->release_held = TRUE;
    batch->patch_owner = result;
    memset(result, 0, sizeof(*result));
    result->owner = batch;
    result->state = DC_PATCH_PREFLIGHT_HELD;

    if (!specs || count != DC_REQUIRED_PATCHES) goto rejected;
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
        UINT_PTR base = (UINT_PTR)specs[i].storage;
        if (!base || specs[i].storage_size < DC_PATCH_SIZE || specs[i].storage_size > DC_PATCH_STORAGE_LIMIT ||
            specs[i].offset > specs[i].storage_size - DC_PATCH_SIZE ||
            base > (UINT_PTR)-1 - specs[i].storage_size) goto rejected;
        targets[i] = specs[i].storage + specs[i].offset;
        for (j = 0; j < i; ++j) {
            if ((UINT_PTR)targets[i] < (UINT_PTR)targets[j] + DC_PATCH_SIZE &&
                (UINT_PTR)targets[j] < (UINT_PTR)targets[i] + DC_PATCH_SIZE) goto rejected;
        }
        if (memcmp(targets[i], specs[i].expected, DC_PATCH_SIZE) != 0) goto rejected;
    }
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) result->receipts[i].slot = i + 1;
    result->state = DC_PATCH_WRITING_HELD;
    for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
        DWORD original_protection, discarded;
        DC_PATCH_RECEIPT* receipt = &result->receipts[i];
        ++result->attempts;
        if (!VirtualProtect(targets[i], DC_PATCH_SIZE, PAGE_EXECUTE_READWRITE, &original_protection)) {
            result->state = DC_PATCH_FAILED_HELD;
            return FALSE;
        }
        memcpy(targets[i], specs[i].replacement, DC_PATCH_SIZE);
        receipt->patched = memcmp(targets[i], specs[i].replacement, DC_PATCH_SIZE) == 0;
        receipt->protection_restored = VirtualProtect(targets[i], DC_PATCH_SIZE, original_protection, &discarded);
        receipt->cache_flushed = FlushInstructionCache(GetCurrentProcess(), targets[i], DC_PATCH_SIZE);
        if (!receipt->patched || !receipt->protection_restored || !receipt->cache_flushed) {
            result->state = DC_PATCH_FAILED_HELD;
            return FALSE;
        }
    }
    result->state = DC_PATCH_COMPLETE_HELD;
    return TRUE;
rejected:
    result->state = DC_PATCH_REJECTED_HELD;
    return FALSE;
}

/* In-process ownership binding prevents accidental use of a copied/foreign result.
   It is not a security boundary or proof that no external writer changed storage. */
static BOOL dc_commit_produced_ips(DC_THREAD_BATCH* batch, const DC_PATCH_RESULT* result,
                                   const DC_IP_MAPPING* mappings, unsigned mapping_count) {
    if (!result || batch->patch_owner != result || result->owner != batch || !batch->release_held ||
        result->state != DC_PATCH_COMPLETE_HELD) return FALSE;
    return dc_commit_ips_impl(batch, result->receipts, DC_REQUIRED_PATCHES, mappings, mapping_count, TRUE);
}
