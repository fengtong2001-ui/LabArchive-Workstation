// PACT-01 v1 contract TypeScript declarations (consumer reference).
// Canonical machine-checked definitions live in ../schemas/pact-v1.schema.json.
// No engine SDK types may be added here (see ../manifest.json compatibility rules).

export const CONTRACT_VERSION = "1.0.0" as const;
export type ContractVersion = `1.${number}.${number}`;

export type Identifier = string;
export type Fingerprint = string;
export type Timestamp = string;

export type ErrorCode =
  | "unsupported_version"
  | "unsupported_capability"
  | "unsupported_format"
  | "unsupported_operation"
  | "invalid_request"
  | "invalid_ref"
  | "not_found"
  | "ref_invalidated"
  | "stale_revision"
  | "version_conflict"
  | "frozen_target"
  | "read_only"
  | "permission_denied"
  | "invalid_command"
  | "type_mismatch"
  | "cycle_detected"
  | "run_cancelled"
  | "timeout"
  | "resource_exhausted"
  | "validation_failed"
  | "fingerprint_mismatch"
  | "commit_conflict"
  | "idempotency_conflict"
  | "session_disposed"
  | "internal_error";

export type ErrorAction =
  | "none"
  | "retry"
  | "reload"
  | "compare"
  | "saveAs"
  | "reselect"
  | "cancel"
  | "reconnect";

export type Selector =
  | { kind: "sheet.cell"; sheet: string; cell: string }
  | { kind: "sheet.range"; sheet: string; range: string }
  | { kind: "document.text"; paragraphId: Identifier; runIndex?: number }
  | { kind: "slide.shape"; slideId: Identifier; shapeId: Identifier }
  | { kind: "analysis.field"; runId: Identifier; field: string };

export interface ObjectRef {
  projectId?: Identifier;
  assetId: Identifier;
  objectId: string;
  kind:
    | "cell"
    | "range"
    | "paragraph"
    | "textRun"
    | "slide"
    | "shape"
    | "chart"
    | "image"
    | "analysisResult"
    | "dataset"
    | "field";
  selector: Selector;
  revision: Identifier;
  displayName?: string;
}

export interface Asset {
  projectId: Identifier;
  assetId: Identifier;
  locator: string;
  fingerprint: Fingerprint;
  format?: string;
  title?: string;
}

export interface Revision {
  revisionId: Identifier;
  assetId?: Identifier;
  parent: Identifier | null;
  hash: Fingerprint;
  createdAt: Timestamp;
  frozen?: boolean;
}

export interface DatasetField {
  fieldId: Identifier;
  type: "number" | "text" | "date" | "boolean" | "formula";
  unit: string | null;
  missing: unknown[];
  rowKey: Identifier;
}

export interface LinkPolicy {
  onInvalid: "markStale" | "fail" | "skip";
  onAmbiguous: "requireReselect" | "fail" | "skip";
}

export interface Link {
  linkId: Identifier;
  source: ObjectRef;
  target: ObjectRef;
  mode: "reference" | "shared" | "frozen";
  policy: LinkPolicy;
}

export interface ChangeScope {
  assetId: Identifier;
  range: string;
  selector?: Selector;
}

export type ValueType = "number" | "text" | "boolean" | "formulaText" | "date" | "null";

export interface PatchOperation {
  op: "set" | "unset";
  target: ObjectRef;
  value?: unknown;
  valueType?: ValueType;
  previousValue?: unknown;
}

export interface ApplyOperation {
  op: "set" | "unset";
  target: ObjectRef;
  value?: unknown;
  valueType?: ValueType;
}

export interface ChangeSet {
  transactionId: Identifier;
  commandId?: Identifier;
  baseRev: Identifier;
  nextRev?: Identifier;
  patch: PatchOperation[];
  inverse: PatchOperation[];
  actor: string;
}

export interface EngineDescriptor {
  name: string;
  version: string;
}

export interface RunOutput {
  outputId: Identifier;
  kind: string;
  value: unknown;
  unit?: string | null;
  revision?: Identifier;
}

export interface Diagnostic {
  code: string;
  message: string;
  severity: "info" | "warning" | "error";
}

export type VersionVector = Record<string, Identifier>;

export interface AnalysisRun {
  runId: Identifier;
  inputRefs: ObjectRef[];
  inputVersions?: VersionVector;
  paramsDigest?: string;
  method: string;
  params: Record<string, unknown>;
  engine: EngineDescriptor;
  seed: number | null;
  outputs: RunOutput[];
  status?: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "stale";
}

export interface Capability {
  capabilityId: string;
  version: string;
  required?: boolean;
}

export interface ErrorScope {
  summary: string;
  assetId?: Identifier;
  sessionId?: Identifier;
  target?: ObjectRef;
  affected?: string[];
}

export interface ContractError {
  code: ErrorCode;
  message: string;
  scope: ErrorScope;
  recoverable: boolean;
  actions: ErrorAction[];
  traceId: string;
  details?: Record<string, unknown>;
}

export interface ErrorResponse {
  ok: false;
  contractVersion: ContractVersion;
  requestId?: string;
  error: ContractError;
}

export interface Event {
  eventId: Identifier;
  seq: number;
  type:
    | "DatasetChanged"
    | "SelectionChanged"
    | "RunCompleted"
    | "RunStale"
    | "RunCancelled"
    | "LinkChanged"
    | "RevisionCommitted"
    | "SessionDisposed";
  sessionId: Identifier;
  transactionId?: Identifier;
  assetId?: Identifier;
  changedRange?: ChangeScope;
  nextRev?: Identifier;
  runId?: Identifier;
  versionVector?: VersionVector;
  payload?: Record<string, unknown>;
}

export interface OpenRequest {
  contractVersion: ContractVersion;
  requestId: string;
  format: string;
  fileHandle: { handleId: Identifier; access: "read" | "readWrite"; scope: string; locator?: string };
  requiredCapabilities?: Capability[];
}
export interface OpenResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  format: string;
  readOnly: boolean;
  readOnlyReason: string | null;
  currentRevision: Identifier;
  capabilities: Capability[];
}

export interface ResolveRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  ref: ObjectRef;
}
export interface ResolveResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  ref: ObjectRef;
  type: string;
  coordinates: Record<string, unknown>;
  source: { assetId: Identifier; revision: Identifier };
  unit: string | null;
  valid: true;
}

export interface ApplyRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  commandId: Identifier;
  baseRev: Identifier;
  operation: ApplyOperation;
  idempotencyKey?: string;
}
export interface ApplyResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  commandId: Identifier;
  transactionId: Identifier;
  baseRev: Identifier;
  nextRev: Identifier;
  changedRange: ChangeScope;
  inverse: PatchOperation[];
  idempotentReplay?: boolean;
  events?: Event[];
}

export interface UndoRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  commandId: Identifier;
  baseRev: Identifier;
  targetTransactionId: Identifier;
}
export interface UndoResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  commandId: Identifier;
  transactionId: Identifier;
  undoneTransactionId: Identifier;
  baseRev: Identifier;
  nextRev: Identifier;
  restoredRange: ChangeScope;
  inverse: PatchOperation[];
}

export interface LinkCreateRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  source: ObjectRef;
  target: ObjectRef;
  mode: "reference" | "shared" | "frozen";
  policy: LinkPolicy;
}
export interface LinkCreateResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  linkId: Identifier;
  affected: ObjectRef[];
}
export interface UnlinkRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  linkId: Identifier;
}
export interface UnlinkResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  linkId: Identifier;
  removed: true;
  affected: ObjectRef[];
}

export interface RunStartRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  runId: Identifier;
  inputRefs: ObjectRef[];
  method: string;
  params: Record<string, unknown>;
  resourceBudget: { maxMemoryMb: number; timeoutMs: number };
}
export interface RunResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  runId: Identifier;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "stale";
  inputVersions: VersionVector;
  currentVersions?: VersionVector;
  paramsDigest?: string;
  engine: EngineDescriptor;
  outputs: RunOutput[];
  diagnostics?: Diagnostic[];
  applied?: boolean;
  historyOnly?: boolean;
}
export interface RunCancelRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  runId: Identifier;
}
export interface RunCancelResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  runId: Identifier;
  cancelled: boolean;
  status: "cancelled" | "alreadyFinished" | "unknown";
}

export interface Candidate {
  candidateId: Identifier;
  mediaType: string;
  sha256: Fingerprint;
  sizeBytes: number;
}
export interface ImpactItem {
  assetId: Identifier;
  target: string;
  kind: string;
}
export interface PrepareRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  assetId: Identifier;
  expectedRevision: Identifier;
  expectedFingerprint: Fingerprint;
  candidate: Candidate;
}
export interface PrepareResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  assetId: Identifier;
  candidateId: Identifier;
  valid: boolean;
  issues: string[];
  backupRef: Identifier | null;
  impactList: ImpactItem[];
}
export interface CommitRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  assetId: Identifier;
  expectedRevision: Identifier;
  expectedFingerprint: Fingerprint;
  candidateId: Identifier;
  idempotencyKey: string;
}
export interface CommitResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  assetId: Identifier;
  transactionId: Identifier;
  previousRevision: Identifier;
  committedRevision: Identifier;
  backupRef: Identifier;
  idempotentReplay: boolean;
}

export interface SnapshotRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  version: Identifier;
  reason: "save" | "crashRecovery" | "close" | "manual";
}
export interface RecoverableView {
  sessionId: Identifier;
  revision: Identifier;
  documents: Array<Record<string, unknown>>;
  draftCount: number;
}
export interface SnapshotResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  snapshotId: Identifier;
  version: Identifier;
  revision: Identifier;
  recoverableView: RecoverableView;
  createdAt: Timestamp;
}
export interface DisposeRequest {
  contractVersion: ContractVersion;
  requestId: string;
  sessionId: Identifier;
  reason: "close" | "error" | "manual" | "crashRecovery";
  releaseSubscriptions: boolean;
}
export interface DisposeResult {
  ok: true;
  contractVersion: ContractVersion;
  requestId?: string;
  sessionId: Identifier;
  disposed: true;
  released: { subscriptions: number; handles: number; timers: number };
  resourcesFreed: string[];
  alreadyDisposed?: boolean;
}
