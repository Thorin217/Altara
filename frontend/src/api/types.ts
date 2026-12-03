// Espejo de backend/src/altara/models.py (contrato §7). Si cambia uno, cambia el otro.

export type SourceType = "excel_titulo" | "excel_texto_libre" | "excel_campo" | "ficha_pdf" | "correo" | "imagen";
export type AttributeStatus = "ok" | "corregido_por_aclaracion" | "convertido" | "en_conflicto";
export type Status = "APROBADO" | "REVISION_HUMANA";
export type ReasonCode =
  | "FALTANTE_OBLIGATORIO" | "CONFLICTO_NO_RESUELTO" | "VOLTAJE_INCOMPATIBLE" | "CATEGORIA_INCIERTA"
  | "CONTENIDO_NO_VERIFICADO" | "TITULO_ENGANOSO" | "EVIDENCIA_INVALIDA" | "AMBIGUEDAD"
  | "PROVEEDOR_EN_OBSERVACION" | "REGLA_PERSONALIZADA" | "UNIDAD_SIN_CONVERSION";

export interface Evidence {
  source_type: SourceType;
  doc_id: string;
  location: string;
  quote: string;
  doc_date?: string | null;
}

export interface AttributeValue {
  name: string;
  value: string | number | boolean;
  unit?: string | null;
  source_value?: string | null;
  conversion?: string | null;
  evidence: Evidence[];
  status: AttributeStatus;
  correction_note?: string | null;
  complement?: string | null;
}

export interface Conflict {
  attribute: string;
  candidates: AttributeValue[];
  resolved: boolean;
  resolution?: string | null;
}

export interface ReviewReason {
  code: ReasonCode;
  rule: string;
  message: string;
  attribute?: string | null;
}

export interface HumanDecision {
  decision: "aprobar" | "rechazar" | "editar";
  user: string;
  ts: string;
  comment: string;
  chosen_values: Record<string, string>;
  filled_values?: Record<string, FilledValue>;
}

export interface FilledValue { value: string; source: string; source_label?: string; note: string; user?: string; ts?: string }

export interface ProductRecord {
  product_id: string;
  supplier: string;
  sku: string;
  brand: string;
  model: string;
  supplier_title: string;
  supplier_category: string;
  category_id: string;
  category_path: string;
  category_evidence: string;
  category_changed: boolean;
  suggested_title: string;
  description: string;
  attributes: AttributeValue[];
  missing_required: string[];
  conflicts: Conflict[];
  status: Status;
  reasons: ReviewReason[];
  notes: string[];
  confidence: number;
  llm_usage: { input_tokens: number; output_tokens: number; cost_usd: number; model: string; latency_ms?: number };
  human_decision?: HumanDecision | null;
  history?: HumanDecision[];
  filled_values?: Record<string, FilledValue>;
  invalid_evidence_count: number;
  source_docs: string[];
  confidence_factors: string[];
  mode: "llm" | "no-llm";
  queue?: { position: number; total: number; prev: string | null; next: string | null };
  supplier_info?: { id: number | null; category_map: string | null };
}

export interface Category {
  category_id: string;
  path: string;
  leaf: string;
  required: string[];
  optional: string[];
}

export interface User {
  id: number;
  email: string;
  name: string;
  role: "revisor" | "admin";
}

export type AttrType = "número" | "entero" | "sí/no" | "texto";

export interface AttributeSpec {
  name: string;
  key: string;
  label: string;
  type: AttrType;
  unit?: string | null;
  required: boolean;
}

export interface CategoryTemplate {
  category_id: string;
  path: string;
  leaf: string;
  attributes: AttributeSpec[];
  response_schema?: Record<string, unknown>;
}

export interface Fragment {
  fragment_id: string;
  product_id: string;
  source_type: SourceType;
  doc_id: string;
  location: string;
  text: string;
  label?: string | null;
  doc_date?: string | null;
}

export interface CatalogProduct {
  product_id: string;
  supplier: string;
  sku: string;
  brand: string;
  model: string;
  supplier_title: string;
  supplier_category: string;
  has_datasheet: boolean;
  has_clarification: boolean;
  status: Status | null;
  category_path: string | null;
}

export interface CatalogProductDetail {
  base: {
    product_id: string; supplier: string; sku: string; brand: string; model: string;
    supplier_title: string; supplier_category: string; free_text: string;
    list_price_usd?: number | null; datasheet?: string | null; clarification?: string | null;
  };
  fragments: Fragment[];
  processed: boolean;
}

export interface RuleParam {
  key: string;
  label: string;
  unit: string;
  min: number;
  max: number;
  value: number | null;
}

export interface PublicationRule {
  rule_id: string;
  topic: string;
  text: string;
  effect: "bloquea" | "corrige" | "controla" | "informa" | "sin_aplicar";
  application: string;
  active: boolean;
  locked: boolean;
  updated_by: string;
  updated_at: string | null;
  params: RuleParam[];
  kind: "sistema" | CustomKind;
  kind_label?: string;
  config: CustomRuleConfig;
}

export type CustomKind = "rango" | "obligatorio" | "prohibidas" | "permitidos" | "ia";
export interface CustomRuleConfig {
  categories?: string[]; suppliers?: string[];
  attribute?: string; min?: number | null; max?: number | null;
  attributes?: string[]; words?: string[]; fields?: string[]; values?: string[]; instruction?: string;
}
export interface CustomRuleIn { kind: CustomKind; topic: string; text: string; effect: "bloquea" | "informa"; config: CustomRuleConfig }
export interface RulesCatalog {
  kinds: Record<CustomKind, string>;
  fields: Record<string, string>;
  attributes: { name: string; label: string; type: string; unit: string | null; categories: string[] }[];
  categories: { category_id: string; path: string; leaf: string }[];
  suppliers: string[];
}
export interface RulePreview {
  evaluated: number; in_scope: number; note: string | null; cost_usd?: number; newly_blocked?: number;
  hits: { product_id: string; title: string; status: Status; message: string }[];
}

export interface RuleChange {
  user: string;
  ts: string;
  change: string;
}

export interface PackageFile {
  name: string;
  kind: string;
  size?: number;
  date?: string | null;
  products: string[];
}

export interface PackageOverview {
  id: number;
  name: string;
  origin: "ejemplo" | "carga";
  uploaded_by: string;
  created_at: string;
  files: PackageFile[];
  products: number;
  suppliers: string[];
  warnings: string[];
  history?: PackageEvent[];
}

export interface PackageEvent { ts: string; user: string; files: string[]; products: string[] }
export interface AddFilesResult { added: string[]; affected: string[]; warnings: string[]; package: PackageOverview }

export interface Evaluation {
  products: number;
  status_hits: number;
  false_approvals: number;
  false_reviews: number;
  hits: Record<string, number>;
  failures: { product_id: string; failed: string[]; expected: Status; got: Status; note: string }[];
}

export interface RunSummary {
  mode: "llm" | "no-llm";
  model: string;
  products: number;
  approved: number;
  review: number;
  by_category: Record<string, { category: string; APROBADO: number; REVISION_HUMANA: number }>;
  by_reason: Record<string, number>;
  corrections: number;
  conversions: number;
  reclassified: number;
  invalid_evidence: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  cost_per_product: number;
  latency_ms_avg: number;
  projection: { products_per_month: number; cost_usd: number };
  warnings: string[];
  evaluation?: Evaluation;
}

export interface Run {
  id: number;
  package_id: number | null;
  mode: "llm" | "no-llm";
  model: string;
  state: "queued" | "running" | "done" | "failed";
  done: number;
  total: number;
  current: string;
  error: string;
  started_by: string;
  started_at: string;
  finished_at: string | null;
  summary: Partial<RunSummary>;
}

export interface PackageRow extends Omit<PackageOverview, "files"> {
  last_run: Run | null;
  active: boolean;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface RecordsPage extends Page<ProductRecord> {
  run_id: number;
  facets: {
    status: Record<Status, number>;
    pending: number;
    decided: number;
    categories: [string, string][];
    suppliers: string[];
  };
}

export interface Metrics {
  run: Run | null;
  summary: Partial<RunSummary>;
  package?: Omit<PackageOverview, "files"> | null;
}

// ------------------------------------------------------------------ proveedores
export type SupplierLevel = "A" | "B" | "C" | null;
export type SupplierPolicy = "auto" | "normal" | "revisar_todo";
export interface SupplierIssue { key: string; label: string; count: number }
export interface SupplierSettings { level_a: number; level_b: number; min_products: number; review_level_c: boolean }
export interface SupplierRow {
  id: number; name: string; policy: SupplierPolicy; policy_label: string; notes: string; updated_by: string;
  products: number; approved?: number; review?: number; rejected?: number;
  approval_rate: number; avg_confidence: number; index: number | null; level: SupplierLevel;
  main_issues: SupplierIssue[]; supervision: string | null; category_maps?: number;
  categories?: Record<string, number>;
}
export interface CategoryMap {
  id: number; supplier: string; supplier_category: string; category_id: string; category: string;
  source: "manual" | "revisor"; created_by: string; created_at: string;
}
export interface SupplierHistoryPoint {
  run_id: number; finished_at: string | null; package: string; mode: "llm" | "no-llm";
  products: number; approved: number; index: number | null; level: SupplierLevel; approval_rate: number;
}
export interface SupplierDetail extends Omit<SupplierRow, "category_maps"> {
  issues_detail: SupplierIssue[];
  history: SupplierHistoryPoint[];
  category_maps: CategoryMap[];
  unmapped: { supplier_category: string; category_id: string; category: string; general: boolean }[];
  settings: SupplierSettings;
  policies: Record<SupplierPolicy, string>;
}
export interface SuppliersPage extends Page<SupplierRow> {
  facets: { A: number; B: number; C: number; sin_nivel: number };
  settings: SupplierSettings;
}

// ------------------------------------------------------------------ formatos de Excel
export interface MappingRequest {
  code: "needs_mapping"; message: string; token: string; sheet: string; headers: string[]; samples: string[][];
  proposal: Record<string, string>; proposed_by_ai: boolean; missing: string[];
  fields: { key: string; label: string; required: boolean }[];
}
export interface ExcelFormat {
  id: number; sheet: string; created_by: string; created_at: string; columns: { field: string; header: string }[];
}

// ------------------------------------------------------------------ taxonomía administrable
export interface TaxCategory {
  category_id: string; levels: string[]; path: string; leaf: string; required: string[]; optional: string[];
  strong: string[]; weak: string[]; supplier_aliases: string[]; title_type: string; title_differentiator: string[];
  active: boolean; updated_by: string; updated_at: string | null; attribute_labels: Record<string, string>; products?: number;
}
export interface TaxAttribute {
  name: string; label: string; type: AttrType; unit: string; aliases: string[]; keywords: string[];
  used_in: string[]; updated_by: string;
}
export interface TaxonomyManage { categories: TaxCategory[]; attributes: TaxAttribute[]; types: AttrType[] }
export type CategoryIn = Pick<TaxCategory, "levels" | "required" | "optional" | "strong" | "weak" | "supplier_aliases" | "title_type" | "title_differentiator">;
export type AttributeIn = Pick<TaxAttribute, "label" | "type" | "unit" | "aliases" | "keywords">;

export interface UnitInfo { unit: string; aliases: string[]; pending: { alias: string; example: string }[]; attributes: string[] }
export interface UnitConversionRow {
  id: number; from_unit: string; to_unit: string; factor: number; status: "activa" | "propuesta";
  source: "sistema" | "manual" | "ia"; alias: string; rationale: string;
  example: { product_id?: string; attribute?: string; value?: string; doc?: string; quote?: string } | null;
  occurrences: number; check: "coincide" | "difiere" | "sin_referencia"; reference: number | null;
  created_by: string; created_at: string | null; approved_by: string;
}
export interface UnitsData { units: UnitInfo[]; conversions: UnitConversionRow[]; proposals: UnitConversionRow[]; liters_per_ft3: number }
