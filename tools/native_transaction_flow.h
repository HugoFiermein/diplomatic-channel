#pragma once
#include "native_fixture_transaction.h"

/* One-shot orchestration over owned fixture storage, not a native installer.
   Caller keeps batch/result/storage alive and disjoint from the flow. */
enum DC_TRANSACTION_PHASE {
    DC_FLOW_NEW, DC_FLOW_PREPARED, DC_FLOW_IP_COMMITTED,
    DC_FLOW_FINALIZED, DC_FLOW_FAILURE_HELD, DC_FLOW_REJECTED
};
typedef struct DC_TRANSACTION_FLOW {
    enum DC_TRANSACTION_PHASE phase;
    DC_THREAD_BATCH* batch;
    DC_PATCH_RESULT* producer_result;
    DC_PATCH_SPEC specs[DC_REQUIRED_PATCHES];
    DC_IP_MAPPING mappings[DC_IP_MAP_LIMIT];
    unsigned mapping_count;
    DC_FIXTURE_TRANSACTION audit;
    BOOL runtime_allowed;
} DC_TRANSACTION_FLOW;

static BOOL dc_begin_flow(DC_TRANSACTION_FLOW* flow, DC_THREAD_BATCH* batch, DC_PATCH_RESULT* result,
                          const DC_PATCH_SPEC* specs, unsigned count,
                          const DC_IP_MAPPING* mappings, unsigned mapping_count) {
    if (!flow || flow->phase != DC_FLOW_NEW) return FALSE;
    flow->runtime_allowed = FALSE;
    flow->phase = DC_FLOW_REJECTED;
    if (!dc_capture_fixture(&flow->audit, batch, result, specs, count, mappings, mapping_count)) return FALSE;
    flow->batch = batch;
    flow->producer_result = result;
    memcpy(flow->specs, specs, sizeof(flow->specs));
    if (mapping_count) memcpy(flow->mappings, mappings, mapping_count * sizeof(*mappings));
    flow->mapping_count = mapping_count;
    flow->phase = DC_FLOW_PREPARED;
    return TRUE;
}

/* No caller-supplied replacement receipts or mappings after capture. */
static BOOL dc_flow_commit(DC_TRANSACTION_FLOW* flow) {
    if (!flow || flow->phase != DC_FLOW_PREPARED) return FALSE;
    flow->phase = DC_FLOW_FAILURE_HELD;
    if (!dc_produce_patches(flow->batch, flow->specs, DC_REQUIRED_PATCHES, flow->producer_result)) return FALSE;
    if (!dc_commit_produced_ips(flow->batch, flow->producer_result, flow->mappings, flow->mapping_count)) return FALSE;
    flow->phase = DC_FLOW_IP_COMMITTED;
    return TRUE;
}

/* Finalization closes only the fixture journal, including failed/unknown attempts.
   VERIFIED never authorizes Resume, unload, rollback or engine operations. */
static BOOL dc_flow_finalize(DC_TRANSACTION_FLOW* flow, const DC_FIXTURE_OBSERVATION* observed, unsigned count) {
    if (!flow || (flow->phase != DC_FLOW_IP_COMMITTED && flow->phase != DC_FLOW_FAILURE_HELD) ||
        flow->audit.phase != DC_FIXTURE_CAPTURED) return FALSE;
    if (!dc_finalize_fixture(&flow->audit, flow->batch, flow->producer_result, observed, count)) return FALSE;
    flow->phase = flow->audit.outcome == DC_FIXTURE_VERIFIED ? DC_FLOW_FINALIZED : DC_FLOW_FAILURE_HELD;
    return TRUE;
}

static BOOL dc_flow_is_held(const DC_TRANSACTION_FLOW* flow) {
    return flow && flow->batch && flow->batch->release_held;
}
