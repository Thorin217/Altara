import type {
  CatalogProduct, CatalogProductDetail, CategoryTemplate, HumanDecision, Metrics, PackageOverview, PackageRow, Page,
  ProductRecord, PublicationRule, RecordsPage, RuleChange, Run, User,
  AttributeIn, CategoryIn, TaxAttribute, TaxCategory, TaxonomyManage, CustomRuleIn, ExcelFormat, RulePreview, RulesCatalog, CategoryMap, SupplierDetail, SupplierPolicy, SupplierSettings, SuppliersPage, UnitConversionRow, UnitsData, AddFilesResult } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public data?: unknown) {
    super(message);
  }
}

/** Se dispara cuando el servidor responde 401: la sesión venció. */
export const SESSION_EXPIRED = "altara:session-expired";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...init,
    headers: isForm ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    let data: unknown;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail && typeof body.detail === "object") {
        data = body.detail;
        detail = (body.detail as { message?: string }).message ?? detail;
      }
    } catch {
      /* cuerpo no JSON */
    }
    if (res.status === 401 && !path.startsWith("/auth/login")) window.dispatchEvent(new Event(SESSION_EXPIRED));
    throw new ApiError(res.status, detail, data);
  }
  return res.json() as Promise<T>;
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

type Query = Record<string, string | number | undefined | null>;
const qs = (q: Query = {}) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};

const send = <T>(method: string, path: string, body?: unknown) =>
  request<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  taxonomyManage: () => request<TaxonomyManage>("/taxonomy/manage"),
  units: () => request<UnitsData>("/units"),
  createUnit: (unit: string, aliases: string[]) => post<UnitsData>("/units", { unit, aliases }),
  updateUnit: (unit: string, aliases: string[]) => send<UnitsData>("PUT", `/units/${encodeURIComponent(unit)}`, { unit, aliases }),
  dismissUnitAlias: (unit: string, alias: string) =>
    send<UnitsData>("DELETE", `/units/${encodeURIComponent(unit)}/pending/${encodeURIComponent(alias)}`),
  createConversion: (from_unit: string, to_unit: string, factor: number) =>
    post<UnitConversionRow>("/conversions", { from_unit, to_unit, factor }),
  saveConversion: (id: number, factor: number) => send<UnitConversionRow>("PUT", `/conversions/${id}`, { factor }),
  deleteConversion: (id: number) => send<{ ok: boolean }>("DELETE", `/conversions/${id}`),
  createCategory: (body: CategoryIn) => post<TaxCategory>("/taxonomy/categories", body),
  updateCategory: (id: string, body: CategoryIn) => send<TaxCategory>("PUT", `/taxonomy/categories/${id}`, body),
  toggleCategory: (id: string, active: boolean) => send<TaxCategory>("PATCH", `/taxonomy/categories/${id}`, { active }),
  createAttribute: (body: AttributeIn) => post<TaxAttribute>("/taxonomy/attributes", body),
  updateAttribute: (name: string, body: AttributeIn) => send<TaxAttribute>("PUT", `/taxonomy/attributes/${encodeURIComponent(name)}`, body),
  confirmMapping: (token: string, mapping: Record<string, string | null>, name: string) =>
    post<PackageOverview>("/packages/mapping", { token, mapping, name }),
  formats: () => request<ExcelFormat[]>("/formats"),
  deleteFormat: (id: number) => send<{ ok: boolean }>("DELETE", `/formats/${id}`),
  rulesCatalog: () => request<RulesCatalog>("/rules/catalog"),
  createRule: (body: CustomRuleIn) => post<PublicationRule>("/rules", body),
  replaceRule: (id: string, body: CustomRuleIn) => send<PublicationRule>("PUT", `/rules/${id}`, body),
  deleteRule: (id: string) => send<{ ok: boolean }>("DELETE", `/rules/${id}`),
  previewRule: (body: CustomRuleIn) => post<RulePreview>("/rules/preview", body),
  suppliers: (q: Query = {}) => request<SuppliersPage>(`/suppliers${qs(q)}`),
  supplier: (id: number) => request<SupplierDetail>(`/suppliers/${id}`),
  updateSupplier: (id: number, body: { policy?: SupplierPolicy; notes?: string }) =>
    send<SupplierDetail>("PATCH", `/suppliers/${id}`, body),
  updateSupplierSettings: (body: Partial<SupplierSettings>) => send<SupplierSettings>("PUT", "/suppliers/settings", body),
  saveCategoryMap: (supplier: string, supplier_category: string, category_id: string) =>
    post<CategoryMap>("/supplier-categories", { supplier, supplier_category, category_id }),
  deleteCategoryMap: (id: number) => send<{ ok: boolean }>("DELETE", `/supplier-categories/${id}`),

  login: (email: string, password: string, remember: boolean) => post<User>("/auth/login", { email, password, remember }),
  logout: () => post<{ ok: boolean }>("/auth/logout"),
  me: () => request<User>("/auth/me"),
  settings: () => request<{ llm_available: boolean; llm_model: string | null }>("/settings"),

  package: () => request<PackageOverview>("/package"),
  supplierTemplateUrl: "/api/supplier-template",
  packageById: (id: number) => request<PackageOverview>(`/packages/${id}`),
  packages: (q: Query = {}) => request<Page<PackageRow>>(`/packages${qs(q)}`),
  upload: (files: File[], name: string) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f, f.name));
    form.append("name", name);
    return request<PackageOverview>("/packages", { method: "POST", body: form });
  },

  addPackageFiles: (id: number, files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f, f.name));
    return request<AddFilesResult>(`/packages/${id}/files`, { method: "POST", body: form });
  },

  runs: (q: Query = {}) => request<Page<Run>>(`/runs${qs(q)}`),
  run: (id: number) => request<Run>(`/runs/${id}`),
  activeRun: () => request<Run | null>("/runs/active"),
  startRun: (body: { package_id?: number; mode: "llm" | "no-llm"; keep_decisions?: boolean }) => post<Run>("/runs", body),

  products: (q: Query = {}) => request<Page<CatalogProduct> & { suppliers: string[] }>(`/catalog/products${qs(q)}`),
  product: (id: string) => request<CatalogProductDetail>(`/catalog/products/${id}`),
  taxonomy: () => request<CategoryTemplate[]>("/taxonomy"),
  template: (id: string) => request<CategoryTemplate>(`/taxonomy/${id}`),

  rules: () => request<PublicationRule[]>("/rules"),
  updateRule: (id: string, body: { text?: string; active?: boolean; params?: Record<string, number> }) =>
    request<PublicationRule>(`/rules/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  ruleHistory: (id: string) => request<RuleChange[]>(`/rules/${id}/history`),

  records: (q: Query = {}) => request<RecordsPage>(`/records${qs(q)}`),
  record: (id: string) => request<ProductRecord>(`/records/${id}`),
  decide: (id: string, body: Pick<HumanDecision, "decision" | "comment" | "chosen_values" | "filled_values">) =>
    post<ProductRecord>(`/records/${id}/decision`, body),
  metrics: () => request<Metrics>("/metrics"),
};
