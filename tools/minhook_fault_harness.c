#include <windows.h>
#include <tlhelp32.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* This harness includes pinned upstream hook.c, not a reimplementation.
   All thread/snapshot/context/patch APIs below are fixture-only substitutes.
   Instruction bytes are ordinary data arrays; they are never executed. */
static BYTE arena[256];
static CONTEXT peer_context, second_context;
static DWORD fixture_error;
static unsigned opens, suspends, resumes, reads, writes, patches, restores, flushes, closes, snapshot_closes;
static unsigned peer_count = 1, peer_cursor;
static BOOL fail_open, fail_suspend, fail_get, fail_set, fail_resume, fail_restore, fail_flush, fail_close, fail_enum;
static BOOL fail_snapshot_close, zero_resume, checked_fixture, ip_fixture;
static unsigned fail_patch, fail_open_at, fail_get_at, fail_set_at;
static HANDLE written_handles[4];
static DWORD64 written_ips[4];
static void require(BOOL ok, const char* message) {
    if (!ok) { fprintf(stderr, "%s\n", message); exit(1); }
}
static HANDLE WINAPI fixture_snapshot(DWORD flags, DWORD process) {
    require(flags == TH32CS_SNAPTHREAD && process == 0, "unexpected snapshot request");
    return (HANDLE)(ULONG_PTR)3;
}
static BOOL WINAPI fixture_first(HANDLE snapshot, LPTHREADENTRY32 entry) {
    require(snapshot == (HANDLE)(ULONG_PTR)3, "not a fixture snapshot");
    peer_cursor = 0;
    if (fail_enum) { fixture_error = ERROR_ACCESS_DENIED; return FALSE; }
    entry->dwSize = sizeof(*entry);
    entry->th32OwnerProcessID = 10;
    entry->th32ThreadID = 2;
    return TRUE;
}
static BOOL WINAPI fixture_next(HANDLE snapshot, LPTHREADENTRY32 entry) {
    (void)snapshot;
    if (++peer_cursor < peer_count) {
        entry->dwSize = sizeof(*entry);
        entry->th32OwnerProcessID = 10;
        entry->th32ThreadID = peer_cursor + 2;
        return TRUE;
    }
    fixture_error = ERROR_NO_MORE_FILES;
    return FALSE;
}
static DWORD WINAPI fixture_process_id(void) { return 10; }
static DWORD WINAPI fixture_thread_id(void) { return 1; }
static DWORD WINAPI fixture_last_error(void) { return fixture_error; }
static HANDLE WINAPI fixture_process(void) { return (HANDLE)(ULONG_PTR)4; }
static HANDLE WINAPI fixture_open(DWORD access, BOOL inherit, DWORD id) {
    DWORD expected_access = THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT;
    if (!checked_fixture) expected_access |= THREAD_QUERY_INFORMATION | THREAD_SET_CONTEXT;
    else if (ip_fixture) expected_access |= THREAD_SET_CONTEXT;
    require(access == expected_access, "unexpected thread access rights");
    require(!inherit && (id == 2 || id == 3), "not a fixture peer");
    ++opens;
    return (fail_open || opens == fail_open_at) ? NULL : (HANDLE)(ULONG_PTR)(id + 1000);
}
static BOOL WINAPI fixture_close(HANDLE handle) {
    require(handle == (HANDLE)(ULONG_PTR)1002 || handle == (HANDLE)(ULONG_PTR)1003 || handle == (HANDLE)(ULONG_PTR)3,
            "not a fixture handle");
    if (handle == (HANDLE)(ULONG_PTR)3) { ++snapshot_closes; return !fail_snapshot_close; }
    ++closes;
    return !fail_close;
}
static DWORD WINAPI fixture_suspend(HANDLE thread) {
    require(thread == (HANDLE)(ULONG_PTR)1002 || thread == (HANDLE)(ULONG_PTR)1003, "not a fixture thread");
    ++suspends;
    return fail_suspend ? (DWORD)-1 : 0;
}
static DWORD WINAPI fixture_resume(HANDLE thread) {
    require(thread == (HANDLE)(ULONG_PTR)1002 || thread == (HANDLE)(ULONG_PTR)1003, "not a fixture thread");
    ++resumes;
    return fail_resume ? (DWORD)-1 : (zero_resume ? 0 : 1);
}
static BOOL WINAPI fixture_get(HANDLE thread, LPCONTEXT context) {
    require(thread == (HANDLE)(ULONG_PTR)1002 || thread == (HANDLE)(ULONG_PTR)1003, "not a fixture thread");
    ++reads;
    if (fail_get || reads == fail_get_at) return FALSE;
    *context = thread == (HANDLE)(ULONG_PTR)1002 ? peer_context : second_context;
    return TRUE;
}
static BOOL WINAPI fixture_set(HANDLE thread, const CONTEXT* context) {
    require(thread == (HANDLE)(ULONG_PTR)1002 || thread == (HANDLE)(ULONG_PTR)1003, "not a fixture thread");
    if (ip_fixture) {
        const CONTEXT* saved = thread == (HANDLE)(ULONG_PTR)1002 ? &peer_context : &second_context;
        require(context->ContextFlags == CONTEXT_CONTROL && context->Rsp == saved->Rsp &&
                context->EFlags == saved->EFlags && context->SegCs == saved->SegCs && context->SegSs == saved->SegSs,
                "IP commit changed non-IP control fields");
    }
    ++writes;
    if (writes <= 4) { written_handles[writes - 1] = thread; written_ips[writes - 1] = context->Rip; }
    if (fail_set || writes == fail_set_at) return FALSE;
    if (thread == (HANDLE)(ULONG_PTR)1002) peer_context = *context;
    else second_context = *context;
    return TRUE;
}
static BOOL WINAPI fixture_protect(LPVOID address, SIZE_T size, DWORD protection, PDWORD old) {
    require(address == arena + 32 || address == arena + 64 || address == arena + 80 || address == arena + 96,
            "patch escaped fixture data");
    require(size == 5, "unexpected patch span");
    if (protection == PAGE_EXECUTE_READWRITE) {
        ++patches;
        *old = PAGE_READONLY;
        return patches != fail_patch;
    }
    require(protection == PAGE_READONLY, "unexpected restore protection");
    ++restores;
    *old = PAGE_EXECUTE_READWRITE;
    return !fail_restore;
}
static BOOL WINAPI fixture_flush(HANDLE process, LPCVOID address, SIZE_T size) {
    require(process == (HANDLE)(ULONG_PTR)4 &&
            (address == arena + 32 || address == arena + 64 || address == arena + 80 || address == arena + 96) && size == 5,
            "flush escaped fixture data");
    ++flushes;
    return !fail_flush;
}

#define CreateToolhelp32Snapshot fixture_snapshot
#define Thread32First fixture_first
#define Thread32Next fixture_next
#define GetCurrentProcessId fixture_process_id
#define GetCurrentThreadId fixture_thread_id
#define GetLastError fixture_last_error
#define GetCurrentProcess fixture_process
#define OpenThread fixture_open
#define CloseHandle fixture_close
#define SuspendThread fixture_suspend
#define ResumeThread fixture_resume
#define GetThreadContext fixture_get
#define SetThreadContext fixture_set
#define VirtualProtect fixture_protect
#define FlushInstructionCache fixture_flush
#pragma warning(push)
#pragma warning(disable: 4244 4310) /* Upstream bitfields/short-jump narrowing, source unchanged. */
#include "hook.c"
#pragma warning(pop)
#include "native_checked_threads.h"
#include "native_checked_ip_commit.h"
#include "native_patch_receipts.h"
#define DC_FIXTURE_AUDIT 1
#include "native_transaction_flow.h"

/* Unexercised buffer/decoder entry points abort rather than allocate executable memory. */
static volatile BOOL reject_unexercised = TRUE;
VOID InitializeBuffer(VOID) {}
VOID UninitializeBuffer(VOID) {}
LPVOID AllocateBuffer(LPVOID origin) { (void)origin; if (reject_unexercised) abort(); return NULL; }
VOID FreeBuffer(LPVOID buffer) { (void)buffer; if (reject_unexercised) abort(); }
BOOL IsExecutableAddress(LPVOID address) { (void)address; if (reject_unexercised) abort(); return FALSE; }
BOOL CreateTrampolineFunction(PTRAMPOLINE trampoline) { (void)trampoline; if (reject_unexercised) abort(); return FALSE; }

static HOOK_ENTRY entries[2];
static void prepare(void) {
    unsigned i;
    require(MH_Initialize() == MH_OK, "fixture heap initialization failed");
    memset(arena, 0xCC, sizeof(arena));
    memset(entries, 0, sizeof(entries));
    for (i = 0; i < 2; ++i) {
        entries[i].pTarget = arena + 32 + i * 32;
        entries[i].pTrampoline = arena + 128 + i * 64;
        entries[i].pDetour = arena + 160 + i * 64;
        entries[i].nIP = 1;
        memset(entries[i].backup, 0xCC, sizeof(entries[i].backup));
    }
    g_hooks.pItems = entries;
    g_hooks.capacity = 2;
    g_hooks.size = 2;
    peer_context.ContextFlags = CONTEXT_CONTROL;
    peer_context.Rsp = 0x12345678;
    peer_context.EFlags = 0x202;
    peer_context.SegCs = 0x33;
    peer_context.SegSs = 0x2B;
    peer_context.Rip = (DWORD64)(ULONG_PTR)entries[1].pTarget;
    second_context = peer_context;
    second_context.Rsp = 0xABCDEF00;
    second_context.EFlags = 0x246;
    second_context.Rip = (DWORD64)(ULONG_PTR)entries[0].pTarget;
}

int main(int argc, char** argv) {
    MH_STATUS status;
    require(argc == 2, "case required");
    prepare();
    if (strncmp(argv[1], "producer-", 9) == 0 || strncmp(argv[1], "audit-", 6) == 0) {
        static DC_THREAD_BATCH batch;
        static DC_FIXTURE_TRANSACTION audit;
        DC_FIXTURE_OBSERVATION observations[2];
        const BOOL auditing = strncmp(argv[1], "audit-", 6) == 0;
        DC_PATCH_SPEC specs[DC_REQUIRED_PATCHES];
        DC_PATCH_RESULT produced = {0}, copied;
        DC_PATCH_RECEIPT bare[DC_REQUIRED_PATCHES];
        BYTE input_snapshot[sizeof(arena)];
        DC_IP_MAPPING mappings[2];
        const unsigned offsets[DC_REQUIRED_PATCHES] = {32, 64, 80, 96};
        unsigned i, before;
        BOOL result;
        memset(&batch, 0, sizeof(batch));
        memset(arena, 0xCC, sizeof(arena));
        opens = suspends = resumes = reads = writes = patches = restores = flushes = closes = snapshot_closes = 0;
        fail_open = fail_suspend = fail_get = fail_set = fail_resume = fail_restore = fail_flush = fail_close =
            fail_enum = fail_snapshot_close = zero_resume = fail_patch = FALSE;
        fail_set_at = 0;
        checked_fixture = ip_fixture = TRUE;
        peer_count = 2;
        require(dc_prepare_ip_threads(&batch), "producer IP preparation failed");
        memset(specs, 0, sizeof(specs));
        for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
            specs[i].storage = arena;
            specs[i].storage_size = sizeof(arena);
            specs[i].offset = offsets[i];
            memset(specs[i].expected, 0xCC, DC_PATCH_SIZE);
            specs[i].replacement[0] = 0xE9;
            specs[i].replacement[1] = (BYTE)(i + 1);
        }
        mappings[0].old_ip = peer_context.Rip;
        mappings[0].new_ip = (DWORD64)(ULONG_PTR)entries[1].pTrampoline;
        mappings[1].old_ip = second_context.Rip;
        mappings[1].new_ip = (DWORD64)(ULONG_PTR)entries[0].pTrampoline;
        if (strncmp(argv[1], "audit-capture-", 14) == 0) {
            if (strcmp(argv[1], "audit-capture-bytes") == 0) arena[96] ^= 1;
            else if (strcmp(argv[1], "audit-capture-held") == 0) batch.release_held = TRUE;
            else if (strcmp(argv[1], "audit-capture-state") == 0) produced.state = DC_PATCH_COMPLETE_HELD;
            else if (strcmp(argv[1], "audit-capture-owner") == 0) batch.patch_owner = &produced;
            else if (strcmp(argv[1], "audit-capture-after") == 0)
                require(dc_produce_patches(&batch, specs, DC_REQUIRED_PATCHES, &produced), "late capture setup failed");
            else require(FALSE, "unknown capture case");
            before = patches;
            require(!dc_capture_fixture(&audit, &batch, &produced, specs, DC_REQUIRED_PATCHES, mappings, 2) &&
                    audit.phase == DC_FIXTURE_CAPTURE_REJECTED && writes == 0 && patches == before &&
                    resumes == 0 && closes == 0, "capture accepted non-pristine plan or performed operations");
            require(HeapDestroy(g_hHeap), "fixture heap cleanup failed");
            return 0;
        }
        if (auditing) require(dc_capture_fixture(&audit, &batch, &produced, specs, DC_REQUIRED_PATCHES, mappings, 2),
                              "fixture capture failed");
        if (strcmp(argv[1], "producer-preflight-bytes") == 0) arena[96] = 0x41;
        if (strcmp(argv[1], "producer-preflight-range") == 0) specs[3].offset = sizeof(arena) - 4;
        if (strcmp(argv[1], "producer-preflight-overlap") == 0) specs[3].offset = 34;
        if (strcmp(argv[1], "producer-protect") == 0 || strcmp(argv[1], "audit-partial") == 0) fail_patch = 2;
        if (strcmp(argv[1], "producer-restore") == 0) fail_restore = TRUE;
        if (strcmp(argv[1], "producer-cache") == 0) fail_flush = TRUE;
        if (strcmp(argv[1], "audit-ip-partial") == 0) fail_set_at = 2;
        memcpy(input_snapshot, arena, sizeof(arena));
        result = dc_produce_patches(&batch, specs, DC_REQUIRED_PATCHES, &produced);
        if (strncmp(argv[1], "producer-preflight-", 19) == 0) {
            require(!result && produced.state == DC_PATCH_REJECTED_HELD && patches == 0 && restores == 0 && flushes == 0 &&
                    memcmp(arena, input_snapshot, sizeof(arena)) == 0,
                    "producer wrote before full preflight");
        } else if (strcmp(argv[1], "producer-protect") == 0 || strcmp(argv[1], "audit-partial") == 0) {
            require(!result && produced.state == DC_PATCH_FAILED_HELD && patches == 2 && restores == 1 && flushes == 1 &&
                    produced.receipts[0].patched && !produced.receipts[1].patched && arena[32] == 0xE9 && arena[64] == 0xCC,
                    "producer protect failure lost partial prefix");
        } else if (strcmp(argv[1], "producer-restore") == 0 || strcmp(argv[1], "producer-cache") == 0) {
            require(!result && produced.state == DC_PATCH_FAILED_HELD && patches == 1 && restores == 1 && flushes == 1 &&
                    produced.receipts[0].patched && produced.receipts[0].protection_restored == !fail_restore &&
                    produced.receipts[0].cache_flushed == !fail_flush, "producer hid failed patch receipt");
        } else {
            require(result && produced.state == DC_PATCH_COMPLETE_HELD && patches == 4 && restores == 4 && flushes == 4,
                    "producer did not measure all receipts");
            for (i = 0; i < DC_REQUIRED_PATCHES; ++i)
                require(memcmp(arena + offsets[i], specs[i].replacement, DC_PATCH_SIZE) == 0 &&
                        produced.receipts[i].slot == i + 1 && produced.receipts[i].patched &&
                        produced.receipts[i].protection_restored && produced.receipts[i].cache_flushed,
                        "producer receipt/byte mismatch");
            if (strcmp(argv[1], "producer-repeat") == 0) {
                copied = produced;
                require(!dc_commit_produced_ips(&batch, &copied, mappings, 2) && writes == 0,
                        "copied producer result accepted");
            }
            if (strcmp(argv[1], "producer-ip-reject") == 0) mappings[1].old_ip = mappings[0].old_ip;
            result = dc_commit_produced_ips(&batch, &produced, mappings, 2);
            if (strcmp(argv[1], "producer-ip-reject") == 0)
                require(!result && writes == 0 && batch.ip_state == DC_IP_REJECTED_HELD,
                        "producer invalid IP map accepted");
            else if (strcmp(argv[1], "audit-ip-partial") == 0)
                require(!result && writes == 2 && batch.ip_state == DC_IP_FAILED_HELD && batch.ip_attempts == 2 && batch.ip_confirmed == 1,
                        "audit partial IP fixture did not fail after confirmed prefix");
            else require(result && writes == 2 && batch.ip_state == DC_IP_COMMITTED_HELD,
                         "measured producer result did not reach IP commit");
        }
        require(produced.owner == &batch && batch.patch_owner == &produced,
                "producer lost owner binding on terminal result");
        if (produced.state != DC_PATCH_COMPLETE_HELD) {
            require(!dc_commit_produced_ips(&batch, &produced, mappings, 2) && writes == 0,
                    "incomplete producer reached IP writes");
            for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
                bare[i].slot = i + 1;
                bare[i].patched = bare[i].protection_restored = bare[i].cache_flushed = TRUE;
            }
            require(batch.ip_state == DC_IP_NEW && !dc_commit_ips(&batch, bare, DC_REQUIRED_PATCHES, mappings, 2) &&
                    writes == 0 && batch.ip_state == DC_IP_NEW, "bare receipts bypassed producer held gate");
        }
        before = patches;
        require(!dc_produce_patches(&batch, specs, DC_REQUIRED_PATCHES, &produced) && patches == before,
                "producer write retried");
        require(batch.release_held && !dc_release_threads(&batch) && resumes == 0 && closes == 0,
                "producer allowed automatic release");
        if (auditing) {
            enum DC_FIXTURE_OUTCOME expected = DC_FIXTURE_VERIFIED;
            const DC_PATCH_RESULT* observed_result = &produced;
            unsigned old_writes = writes, old_restores = restores, old_flushes = flushes;
            observations[0].id = 2;
            observations[0].handle = batch.entries[0].handle;
            observations[0].context = peer_context;
            observations[1].id = 3;
            observations[1].handle = batch.entries[1].handle;
            observations[1].context = second_context;
            if (strcmp(argv[1], "audit-bytes") == 0) { arena[96] ^= 0x10; expected = DC_FIXTURE_UNKNOWN; }
            if (strcmp(argv[1], "audit-first") == 0) { arena[32] ^= 0x10; arena[96] ^= 0x20; expected = DC_FIXTURE_UNKNOWN; }
            if (strcmp(argv[1], "audit-ip-partial") == 0) expected = DC_FIXTURE_UNKNOWN;
            if (strncmp(argv[1], "audit-observed-", 15) == 0) {
                expected = DC_FIXTURE_UNKNOWN;
                if (strcmp(argv[1], "audit-observed-id") == 0) ++observations[1].id;
                else if (strcmp(argv[1], "audit-observed-handle") == 0) observations[1].handle = observations[0].handle;
                else if (strcmp(argv[1], "audit-observed-rip") == 0) ++observations[1].context.Rip;
                else if (strcmp(argv[1], "audit-observed-rsp") == 0) ++observations[1].context.Rsp;
                else if (strcmp(argv[1], "audit-observed-flags") == 0) observations[1].context.EFlags ^= 1;
                else if (strcmp(argv[1], "audit-observed-cs") == 0) observations[1].context.SegCs ^= 1;
                else if (strcmp(argv[1], "audit-observed-ss") == 0) observations[1].context.SegSs ^= 1;
                else if (strcmp(argv[1], "audit-observed-context-flags") == 0) observations[1].context.ContextFlags = 0;
                else require(FALSE, "unknown observation mutation");
            }
            if (strcmp(argv[1], "audit-copy") == 0) { copied = produced; observed_result = &copied; expected = DC_FIXTURE_REJECTED; }
            if (strcmp(argv[1], "audit-partial") == 0) expected = DC_FIXTURE_FAILED;
            if (strcmp(argv[1], "audit-owner-result") == 0) { produced.owner = NULL; expected = DC_FIXTURE_REJECTED; }
            if (strcmp(argv[1], "audit-owner-batch") == 0) { batch.patch_owner = NULL; expected = DC_FIXTURE_REJECTED; }
            require(dc_finalize_fixture(&audit, &batch, observed_result, observations, 2) && audit.outcome == expected,
                    "fixture terminal classification wrong");
            require(audit.scanned_mask == (expected == DC_FIXTURE_REJECTED ? 0u : 15u),
                    "fixture scan completeness not explicit");
            if (expected == DC_FIXTURE_FAILED) require(audit.changed_mask == 1 && audit.unexpected_mask == 0,
                                                      "fixture partial-byte map wrong");
            if (strcmp(argv[1], "audit-first") == 0)
                require(audit.changed_mask == 6 && audit.unexpected_mask == 9, "UNKNOWN lost later targets from masks");
            if (strcmp(argv[1], "audit-ip-partial") == 0)
                require(audit.changed_mask == 15 && audit.unexpected_mask == 0, "partial IP failure lost byte audit");
            if (strncmp(argv[1], "audit-observed-", 15) == 0) {
                require(audit.changed_mask == 15 && audit.unexpected_mask == 0,
                        "observation mismatch lost byte audit");
                observations[1].id = 3;
                observations[1].handle = batch.entries[1].handle;
                observations[1].context = second_context;
            }
            require(!dc_finalize_fixture(&audit, &batch, observed_result, observations, 2) && audit.outcome == expected &&
                    !dc_fixture_runtime_allowed() && batch.release_held && !dc_release_threads(&batch) &&
                    writes == old_writes && patches == before && restores == old_restores && flushes == old_flushes &&
                    resumes == 0 && closes == 0,
                    "fixture finalization retried operations or unlocked real batch");
        }
        require(HeapDestroy(g_hHeap), "fixture heap cleanup failed");
        return 0;
    }
    if (strncmp(argv[1], "flow-", 5) == 0) {
        static DC_THREAD_BATCH batch;
        static DC_TRANSACTION_FLOW flow;
        static DC_PATCH_SPEC specs[DC_REQUIRED_PATCHES];
        static DC_IP_MAPPING mappings[2];
        static DC_PATCH_RESULT produced;
        static DC_FIXTURE_OBSERVATION observations[2];
        const unsigned offsets[DC_REQUIRED_PATCHES] = {32, 64, 80, 96};
        unsigned i, old_writes, old_patches, old_restores, old_flushes;
        BOOL result;
        const BOOL partial_ip = strcmp(argv[1], "flow-ip-partial") == 0;
        const enum DC_FIXTURE_OUTCOME expected = partial_ip ? DC_FIXTURE_UNKNOWN :
            (strcmp(argv[1], "flow-failure") == 0 || strcmp(argv[1], "flow-incomplete") == 0 ? DC_FIXTURE_FAILED : DC_FIXTURE_VERIFIED);
        const DWORD64 original_ip = peer_context.Rip;
        const DWORD64 original_second = second_context.Rip;
        memset(&batch, 0, sizeof(batch));
        memset(&flow, 0, sizeof(flow));
        memset(&produced, 0, sizeof(produced));
        memset(arena, 0xCC, sizeof(arena));
        opens = suspends = resumes = reads = writes = patches = restores = flushes = closes = snapshot_closes = 0;
        fail_open = fail_suspend = fail_get = fail_set = fail_resume = fail_restore = fail_flush = fail_close =
            fail_enum = fail_snapshot_close = zero_resume = fail_patch = FALSE;
        fail_set_at = 0;
        checked_fixture = ip_fixture = TRUE;
        peer_count = 2;
        memset(specs, 0, sizeof(specs));
        for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
            specs[i].storage = arena;
            specs[i].storage_size = sizeof(arena);
            specs[i].offset = offsets[i];
            memset(specs[i].expected, 0xCC, DC_PATCH_SIZE);
            specs[i].replacement[0] = 0xE9;
            specs[i].replacement[1] = (BYTE)(i + 1);
        }
        mappings[0].old_ip = original_ip;
        mappings[0].new_ip = (DWORD64)(ULONG_PTR)entries[1].pTrampoline;
        mappings[1].old_ip = original_second;
        mappings[1].new_ip = (DWORD64)(ULONG_PTR)entries[0].pTrampoline;
        if (strcmp(argv[1], "flow-failure") == 0) fail_patch = 2;
        if (strcmp(argv[1], "flow-incomplete") == 0) fail_restore = TRUE;
        if (strcmp(argv[1], "flow-ip-partial") == 0) fail_set_at = 2;
        require(dc_prepare_ip_threads(&batch), "flow IP preparation failed");
        require(dc_begin_flow(&flow, &batch, &produced, specs, DC_REQUIRED_PATCHES, mappings, 2),
                "flow capture rejected valid unmodified plan");
        require(flow.audit.phase == DC_FIXTURE_CAPTURED && flow.phase == DC_FLOW_PREPARED &&
                flow.producer_result == &produced && !dc_flow_is_held(&flow) && patches == 0 && writes == 0,
                "flow capture wrote bytes or lost result identity");
        require(!dc_flow_finalize(&flow, observations, 2), "flow finalized before commit");
        if (strncmp(argv[1], "flow-plan-", 10) == 0) {
            if (strcmp(argv[1], "flow-plan-expected") == 0) specs[3].expected[0] = 0x41;
            else if (strcmp(argv[1], "flow-plan-replacement") == 0) specs[3].replacement[0] = 0x42;
            else if (strcmp(argv[1], "flow-plan-offset") == 0) specs[3].offset = 112;
            else if (strcmp(argv[1], "flow-plan-mapping-old") == 0) mappings[1].old_ip = 1;
            else if (strcmp(argv[1], "flow-plan-mapping-new") == 0) mappings[1].new_ip = 1;
            else require(FALSE, "unknown caller plan mutation");
        }
        result = dc_flow_commit(&flow);
        observations[0].id = 2; observations[0].handle = batch.entries[0].handle; observations[0].context = peer_context;
        observations[1].id = 3; observations[1].handle = batch.entries[1].handle; observations[1].context = second_context;
        if (strcmp(argv[1], "flow-success") == 0 || strcmp(argv[1], "flow-repeat") == 0 ||
            strncmp(argv[1], "flow-plan-", 10) == 0) {
            require(result && patches == 4 && restores == 4 && flushes == 4 && writes == 2 &&
                    batch.ip_state == DC_IP_COMMITTED_HELD && batch.ip_attempts == 2 && batch.ip_confirmed == 2 &&
                    peer_context.Rip == (DWORD64)(ULONG_PTR)entries[1].pTrampoline &&
                    second_context.Rip == (DWORD64)(ULONG_PTR)entries[0].pTrampoline &&
                    batch.entries[0].context.Rip == original_ip && batch.entries[1].context.Rip == original_second,
                    "flow success did not commit exact IPs using saved contexts");
            for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
                const BYTE expected_bytes[DC_PATCH_SIZE] = {0xE9, (BYTE)(i + 1), 0, 0, 0};
                require(memcmp(arena + offsets[i], expected_bytes, DC_PATCH_SIZE) == 0,
                        "flow did not write captured replacement at captured offset");
            }
            require(arena[112] == 0xCC, "flow wrote caller-mutated target");
        } else if (strcmp(argv[1], "flow-failure") == 0) {
            require(!result && produced.state == DC_PATCH_FAILED_HELD && patches == 2 && restores == 1 && flushes == 1 &&
                    writes == 0 && batch.ip_state == DC_IP_NEW, "flow patch failure reached IP commit");
        } else if (strcmp(argv[1], "flow-incomplete") == 0) {
            require(!result && produced.state == DC_PATCH_FAILED_HELD && patches == 1 && restores == 1 && flushes == 1 &&
                    !produced.receipts[0].protection_restored && writes == 0 && batch.ip_state == DC_IP_NEW,
                    "flow incomplete receipt reached IP commit");
        } else if (strcmp(argv[1], "flow-ip-partial") == 0) {
            require(!result && produced.state == DC_PATCH_COMPLETE_HELD && patches == 4 && writes == 2 &&
                    batch.ip_state == DC_IP_FAILED_HELD && batch.ip_attempts == 2 && batch.ip_confirmed == 1 &&
                    peer_context.Rip == mappings[0].new_ip && second_context.Rip == original_second,
                    "flow partial IP commit hid confirmed prefix");
        } else require(FALSE, "unknown flow case");
        old_writes = writes; old_patches = patches; old_restores = restores; old_flushes = flushes;
        require(dc_flow_finalize(&flow, observations, 2), "flow audit did not finalize");
        require(flow.phase == (result ? DC_FLOW_FINALIZED : DC_FLOW_FAILURE_HELD) &&
                flow.audit.outcome == expected &&
                flow.audit.scanned_mask == 15 && flow.audit.changed_mask == (result || partial_ip ? 15u : 1u) &&
                flow.audit.unexpected_mask == 0 && flow.audit.result == &produced &&
                batch.patch_owner == &produced && produced.owner == &batch && dc_flow_is_held(&flow) &&
                !flow.runtime_allowed, "flow terminal audit or ownership wrong");
        require(!dc_flow_finalize(&flow, observations, 2) && !dc_flow_commit(&flow) &&
                !dc_begin_flow(&flow, &batch, &produced, specs, DC_REQUIRED_PATCHES, mappings, 2) &&
                flow.phase == (result ? DC_FLOW_FINALIZED : DC_FLOW_FAILURE_HELD) &&
                flow.audit.outcome == expected &&
                dc_flow_is_held(&flow) && !dc_release_threads(&batch) &&
                writes == old_writes && patches == old_patches && restores == old_restores && flushes == old_flushes &&
                resumes == 0 && closes == 0, "flow repeated operations, reset journal or released batch");
        require(HeapDestroy(g_hHeap), "fixture heap cleanup failed");
        return 0;
    }
    if (strncmp(argv[1], "ip-", 3) == 0) {
        static DC_THREAD_BATCH batch;
        DC_PATCH_RECEIPT receipts[DC_REQUIRED_PATCHES];
        DC_IP_MAPPING mappings[2];
        const DWORD64 original_ip = peer_context.Rip;
        const DWORD64 original_second = second_context.Rip;
        unsigned i;
        BOOL result;
        checked_fixture = TRUE;
        ip_fixture = strcmp(argv[1], "ip-receipt-access") != 0;
        peer_count = 2;
        if (ip_fixture) require(dc_prepare_ip_threads(&batch), "IP preparation failed");
        else require(dc_prepare_threads(&batch), "read-only preparation failed");
        for (i = 0; i < DC_REQUIRED_PATCHES; ++i) {
            receipts[i].slot = i + 1;
            receipts[i].patched = receipts[i].protection_restored = receipts[i].cache_flushed = TRUE;
        }
        mappings[0].old_ip = original_ip;
        mappings[0].new_ip = (DWORD64)(ULONG_PTR)entries[1].pTrampoline;
        mappings[1].old_ip = original_second;
        mappings[1].new_ip = (DWORD64)(ULONG_PTR)entries[0].pTrampoline;
        if (strcmp(argv[1], "ip-receipt-patch") == 0) receipts[3].patched = FALSE;
        if (strcmp(argv[1], "ip-receipt-restore") == 0) receipts[3].protection_restored = FALSE;
        if (strcmp(argv[1], "ip-receipt-cache") == 0) receipts[3].cache_flushed = FALSE;
        if (strcmp(argv[1], "ip-receipt-slot") == 0) receipts[3].slot = 3;
        if (strcmp(argv[1], "ip-map") == 0) mappings[1].old_ip = mappings[0].old_ip;
        if (strcmp(argv[1], "ip-batch") == 0) batch.entries[1].context.ContextFlags = 0;
        if (strcmp(argv[1], "ip-partial") == 0) fail_set_at = 2;
        result = dc_commit_ips(&batch, receipts,
                               strcmp(argv[1], "ip-receipt-missing") == 0 ? DC_REQUIRED_PATCHES - 1 : DC_REQUIRED_PATCHES,
                               mappings, strcmp(argv[1], "ip-success") == 0 ? 1u : 2u);
        if (strncmp(argv[1], "ip-receipt-", 11) == 0 || strcmp(argv[1], "ip-map") == 0 || strcmp(argv[1], "ip-batch") == 0) {
            require(!result && batch.ip_state == DC_IP_REJECTED_HELD && writes == 0 &&
                    peer_context.Rip == original_ip && second_context.Rip == original_second,
                    "invalid IP commit reached SetContext");
        } else if (strcmp(argv[1], "ip-partial") == 0) {
            require(!result && batch.ip_state == DC_IP_FAILED_HELD && batch.ip_attempts == 2 && batch.ip_confirmed == 1 &&
                    peer_context.Rip == mappings[0].new_ip && second_context.Rip == original_second,
                    "IP failure lost confirmed prefix or claimed rollback");
        } else if (strcmp(argv[1], "ip-success") == 0) {
            require(result && batch.ip_state == DC_IP_COMMITTED_HELD && writes == 1 &&
                    peer_context.Rip == mappings[0].new_ip && second_context.Rip == original_second &&
                    written_handles[0] == (HANDLE)(ULONG_PTR)1002 && written_ips[0] == mappings[0].new_ip,
                    "matching/unmatched IP commit wrong");
        } else {
            require(strcmp(argv[1], "ip-repeat") == 0 && result && writes == 2 &&
                    written_handles[0] == (HANDLE)(ULONG_PTR)1002 && written_handles[1] == (HANDLE)(ULONG_PTR)1003,
                    "two-handle IP commit wrong");
        }
        require(batch.entries[0].context.Rip == original_ip && batch.entries[1].context.Rip == original_second,
                "IP commit overwrote saved contexts");
        require(batch.release_held && !dc_release_threads(&batch) && resumes == 0 && closes == 0,
                "IP attempt allowed automatic Resume/Close");
        i = writes;
        require(!dc_commit_ips(&batch, receipts, DC_REQUIRED_PATCHES, mappings, 2) && writes == i &&
                !dc_release_threads(&batch) && resumes == 0 && closes == 0, "IP commit/release repeated");
        require(patches == 0 && restores == 0 && flushes == 0, "IP component performed patch operations");
        require(HeapDestroy(g_hHeap), "fixture heap cleanup failed");
        return 0;
    }
    if (strncmp(argv[1], "checked-", 8) == 0) {
        DC_THREAD_BATCH batch = {0};
        const DWORD64 original_ip = peer_context.Rip;
        checked_fixture = TRUE;
        if (strcmp(argv[1], "checked-open") == 0) {
            fail_open = TRUE;
            require(!dc_prepare_threads(&batch) && batch.error == DC_THREAD_OPEN && suspends == 0 && closes == 0,
                    "checked open failure not reported");
        } else if (strcmp(argv[1], "checked-suspend") == 0) {
            fail_suspend = TRUE;
            require(!dc_prepare_threads(&batch) && batch.error == DC_THREAD_SUSPEND && resumes == 0 && closes == 1,
                    "checked suspend failure cleanup wrong");
        } else if (strcmp(argv[1], "checked-context") == 0) {
            fail_get = TRUE;
            require(!dc_prepare_threads(&batch) && batch.error == DC_THREAD_CONTEXT && resumes == 1 && closes == 1,
                    "checked context failure cleanup wrong");
        } else if (strcmp(argv[1], "checked-resume") == 0) {
            require(dc_prepare_threads(&batch), "checked preparation failed");
            fail_resume = TRUE;
            require(!dc_release_threads(&batch) && batch.cleanup_errors == DC_THREAD_RESUME_FAILED &&
                    resumes == 1 && closes == 0 && batch.entries[0].handle != NULL && batch.entries[0].suspended,
                    "checked resume failure lost retained ownership");
            require(!dc_release_threads(&batch) && resumes == 1 && closes == 0, "unknown resume retried");
        } else if (strcmp(argv[1], "checked-close") == 0) {
            require(dc_prepare_threads(&batch), "checked preparation failed");
            fail_close = TRUE;
            require(!dc_release_threads(&batch) && batch.cleanup_errors == DC_THREAD_CLOSE_FAILED &&
                    resumes == 1 && closes == 1 && batch.entries[0].handle != NULL && !batch.entries[0].suspended,
                    "checked close failure lost retained ownership");
            require(!dc_release_threads(&batch) && resumes == 1 && closes == 1, "unknown close retried");
        } else if (strcmp(argv[1], "checked-success") == 0) {
            require(dc_prepare_threads(&batch) && batch.count == 1 && batch.phase == DC_THREADS_PREPARED,
                    "checked preparation failed");
            require(dc_release_threads(&batch) && opens == 1 && suspends == 1 && reads == 1 && resumes == 1 && closes == 1,
                    "checked handles reopened or cleanup wrong");
            require(!dc_prepare_threads(&batch) && opens == 1, "checked preparation repeated");
        } else if (strcmp(argv[1], "checked-zero-resume") == 0) {
            require(dc_prepare_threads(&batch), "checked preparation failed");
            zero_resume = TRUE;
            require(!dc_release_threads(&batch) && batch.cleanup_errors == DC_THREAD_RESUME_ANOMALY &&
                    batch.phase == DC_THREADS_RETAINED && resumes == 1 && closes == 0,
                    "zero resume count accepted as confirmed decrement");
            require(!dc_release_threads(&batch) && resumes == 1, "zero resume retried");
        } else if (strcmp(argv[1], "checked-snapshot-close") == 0) {
            fail_snapshot_close = TRUE;
            require(!dc_prepare_threads(&batch) && batch.cleanup_errors == DC_THREAD_SNAPSHOT_CLOSE_FAILED &&
                    batch.phase == DC_THREADS_RETAINED && opens == 0 && snapshot_closes == 1,
                    "snapshot close failure accepted or repeated");
            require(!dc_release_threads(&batch) && snapshot_closes == 1, "snapshot close retried");
        } else if (strcmp(argv[1], "checked-multiple-open") == 0 || strcmp(argv[1], "checked-multiple-context") == 0) {
            BOOL context_failure = strcmp(argv[1], "checked-multiple-context") == 0;
            peer_count = 2;
            if (context_failure) fail_get_at = 2;
            else fail_open_at = 2;
            require(!dc_prepare_threads(&batch) && batch.error == (context_failure ? DC_THREAD_CONTEXT : DC_THREAD_OPEN),
                    "second peer failure not reported");
            require(opens == 2 && resumes == (context_failure ? 2u : 1u) && closes == (context_failure ? 2u : 1u) &&
                    batch.phase == DC_THREADS_RELEASED && batch.entries[0].handle == NULL && batch.entries[1].handle == NULL,
                    "earlier peers not released exactly once");
        } else if (strcmp(argv[1], "checked-bounds") == 0) {
            fail_enum = TRUE;
            require(!dc_prepare_threads(&batch) && batch.error == DC_THREAD_ENUM && opens == 0,
                    "enumeration failure accepted");
            memset(&batch, 0, sizeof(batch));
            fail_enum = FALSE;
            peer_count = DC_THREAD_LIMIT + 1;
            require(!dc_prepare_threads(&batch) && batch.error == DC_THREAD_CAPACITY && opens == 0,
                    "thread capacity accepted or opened peers prematurely");
        } else require(FALSE, "unknown checked case");
        require(patches == 0 && writes == 0 && restores == 0 && flushes == 0 && peer_context.Rip == original_ip,
                "checked preparation changed patches or IP");
        require(HeapDestroy(g_hHeap), "fixture heap cleanup failed");
        return 0;
    }
    if (strcmp(argv[1], "open") == 0) {
        fail_open = TRUE;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && opens == 1 && suspends == 0 && patches == 2 && resumes == 0,
                "stock open failure no longer reproduces");
    } else if (strcmp(argv[1], "suspend") == 0) {
        fail_suspend = TRUE;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && suspends == 1 && patches == 2 && reads == 0 && resumes == 0,
                "stock suspend failure no longer reproduces");
    } else if (strcmp(argv[1], "context") == 0) {
        fail_get = TRUE;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && reads == 1 && writes == 0 && patches == 2,
                "stock get-context failure no longer reproduces");
        entries[0].isEnabled = entries[1].isEnabled = FALSE;
        fail_get = FALSE;
        fail_set = TRUE;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && writes == 1 && peer_context.Rip == (DWORD64)(ULONG_PTR)entries[1].pTarget,
                "stock set-context failure no longer reproduces");
    } else if (strcmp(argv[1], "resume") == 0) {
        fail_resume = TRUE;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && resumes == 1 && entries[0].isEnabled && entries[1].isEnabled,
                "stock resume failure no longer reproduces");
    } else if (strcmp(argv[1], "partial") == 0) {
        fail_patch = 2;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_ERROR_MEMORY_PROTECT && entries[0].isEnabled && !entries[1].isEnabled,
                "stock partial prefix no longer reproduces");
        require(arena[32] == 0xE9 && arena[64] == 0xCC && resumes == 1 &&
                peer_context.Rip == (DWORD64)(ULONG_PTR)entries[1].pTrampoline,
                "premapped IP/partial patch mismatch no longer reproduces");
    } else if (strcmp(argv[1], "restore") == 0 || strcmp(argv[1], "cache") == 0) {
        fail_restore = strcmp(argv[1], "restore") == 0;
        fail_flush = strcmp(argv[1], "cache") == 0;
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && restores == 2 && flushes == 2 && entries[0].isEnabled && entries[1].isEnabled,
                "stock ignored patch receipts no longer reproduce");
    } else if (strcmp(argv[1], "success") == 0) {
        status = EnableAllHooksLL(TRUE);
        require(status == MH_OK && opens == 2 && suspends == 1 && reads == 1 && writes == 1 && resumes == 1 &&
                patches == 2 && restores == 2 && flushes == 2 && arena[32] == 0xE9 && arena[64] == 0xE9,
                "positive fixture control failed");
    } else require(FALSE, "unknown case");
    /* No MH_Uninitialize: g_hooks points to fixture static storage, not its private heap.
       Release only the actual private heap; no library cleanup/hook operations are tested. */
    require(HeapDestroy(g_hHeap), "fixture heap cleanup failed");
    g_hHeap = NULL;
    return 0;
}
