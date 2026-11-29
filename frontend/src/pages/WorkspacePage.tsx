import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, CheckCircle2, AlertCircle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const API = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
type Row = Record<string, any>;
type PageName = "Inventory" | "Sales History" | "Demand Forecast" | "Expiry Risk" | "Recommendations" | "Waste Reports" | "Model Metrics" | "Settings";

async function request(path: string, init?: RequestInit) {
  const response = await fetch(`${API}${path}`, { ...init, headers: { ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers } });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`);
  return payload;
}

const money = (value: unknown) => `₹${Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const cell = (value: unknown) => value == null || value === "" ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);

export default function WorkspacePage({ page }: { page: PageName }) {
  const [data, setData] = useState<Row>({});
  const [inventory, setInventory] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [batchId, setBatchId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [salePrice, setSalePrice] = useState("");
  const [wasteReason, setWasteReason] = useState("Expired or spoiled");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [stockEdits, setStockEdits] = useState<Record<number, string>>({});

  const load = useCallback(async () => {
    setLoading(true); setError(""); setMessage("");
    try {
      const paths: Record<PageName, string> = {
        "Inventory": "/api/inventory/?limit=1000",
        "Sales History": "/api/sales?limit=500",
        "Demand Forecast": "/api/forecast?days=7",
        "Expiry Risk": "/api/inventory/risk?days=30",
        "Recommendations": "/api/recommendations",
        "Waste Reports": "/api/waste",
        "Model Metrics": "/api/model-metrics",
        "Settings": "/api/system-status",
      };
      const result = await request(paths[page]);
      setData(result);
      if (page === "Sales History" || page === "Inventory" || page === "Waste Reports") {
        const inv = await request("/api/inventory/?limit=1000");
        const rows = Array.isArray(inv.items) ? inv.items : [];
        setInventory(rows);
        if (!batchId && rows.length) setBatchId(String(rows.find((x: Row) => Number(x.quantity_remaining) > 0)?.batch_id || rows[0].batch_id));
      }
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to load data"); }
    finally { setLoading(false); }
  }, [page, refreshKey]);

  useEffect(() => { void load(); }, [load]);

  const rows: Row[] = useMemo(() => {
    if (page === "Inventory") return data.items || [];
    if (page === "Sales History" || page === "Expiry Risk" || page === "Recommendations" || page === "Demand Forecast") return data.items || [];
    if (page === "Waste Reports") return data.items || [];
    return [];
  }, [data, page]);

  const recordSale = async (event: React.FormEvent) => {
    event.preventDefault(); setSaving(true); setError(""); setMessage("");
    try {
      const body: Row = { batch_id: Number(batchId), quantity_sold: Number(quantity) };
      if (salePrice.trim()) body.unit_selling_price = Number(salePrice);
      const result = await request("/api/sales", { method: "POST", body: JSON.stringify(body) });
      setMessage(`${result.message}. Remaining stock: ${result.quantity_remaining} units.`);
      setQuantity("1"); setSalePrice(""); setRefreshKey(v => v + 1);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not record sale"); }
    finally { setSaving(false); }
  };

  const recordWaste = async (event: React.FormEvent) => {
    event.preventDefault(); setSaving(true); setError(""); setMessage("");
    try {
      const result = await request("/api/waste/records", { method: "POST", body: JSON.stringify({ batch_id: Number(batchId), quantity_wasted: Number(quantity), reason: wasteReason }) });
      setMessage(`${result.message}. Remaining stock: ${result.quantity_remaining} units.`);
      setQuantity("1"); setRefreshKey(v => v + 1);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not record waste"); }
    finally { setSaving(false); }
  };

  const updateStock = async (id: number) => {
    const value = Number(stockEdits[id]);
    if (!Number.isInteger(value) || value < 0) { setError("Enter a valid stock quantity (0 or more)."); return; }
    try {
      await request(`/api/inventory/${id}`, { method: "PATCH", body: JSON.stringify({ quantity_remaining: value }) });
      setMessage(`Batch ${id} stock updated.`); setRefreshKey(v => v + 1);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not update stock"); }
  };

  const heading = {
    "Inventory": "Live inventory batches", "Sales History": "Recorded sales transactions",
    "Demand Forecast": "7-day demand outlook", "Expiry Risk": "Expiry risk and alerts",
    "Recommendations": "Inventory action recommendations", "Waste Reports": "Waste and cost summary",
    "Model Metrics": "Model and data availability", "Settings": "System settings and connection status",
  }[page];

  const cards: { label: string; value: string; detail?: string }[] = page === "Inventory" ? [
    { label: "Batches", value: String(data.total ?? rows.length) },
    { label: "Units in stock", value: String(rows.reduce((n, r) => n + Number(r.quantity_remaining || 0), 0)) },
    { label: "Products represented", value: String(new Set(rows.map(r => r.product_id)).size) },
  ] : page === "Sales History" ? [
    { label: "Transactions", value: String(data.total ?? rows.length) },
    { label: "Units sold", value: String(rows.reduce((n, r) => n + Number(r.quantity_sold || 0), 0)) },
    { label: "Recorded revenue", value: money(rows.reduce((n, r) => n + Number(r.total_amount || 0), 0)) },
  ] : page === "Demand Forecast" ? [
    { label: "Products forecast", value: String(rows.length) },
    { label: "Forecast units", value: String(rows.reduce((n, r) => n + Number(r.forecast_demand || 0), 0)) },
    { label: "Potential shortages", value: String(rows.filter(r => r.status === "Potential shortage").length) },
  ] : page === "Expiry Risk" ? [
    { label: "At-risk batches", value: String(data.total ?? rows.length) },
    { label: "Overdue", value: String(rows.filter(r => r.risk_level === "Overdue").length) },
    { label: "Critical (0–3 days)", value: String(rows.filter(r => r.risk_level === "Critical").length) },
  ] : page === "Recommendations" ? [
    { label: "Recommendations", value: String(data.total ?? rows.length) },
    { label: "Urgent", value: String(rows.filter(r => r.priority === "Urgent").length) },
    { label: "High priority", value: String(rows.filter(r => r.priority === "High").length) },
  ] : page === "Waste Reports" ? [
    { label: "Recorded waste units", value: String(data.recorded_waste_units ?? 0) },
    { label: "Recorded waste cost", value: money(data.recorded_waste_cost) },
    { label: "Dataset simulated units", value: String(data.simulated_waste_units ?? 0) },
  ] : page === "Model Metrics" ? [
    { label: "Model artifacts", value: data.model_artifacts_available ? "2 trained" : "Not found" },
    { label: "Stockout classifier F1", value: String(data.evaluation_metrics?.models?.stockout_classifier?.metrics?.f1 ?? "—") },
    { label: "Demand model MAE", value: String(data.evaluation_metrics?.models?.demand_forecast?.metrics?.mae ?? "—") },
  ] : [
    { label: "API", value: data.api || "Checking" }, { label: "Database", value: data.database || "Checking" },
    { label: "Sales records", value: String(data.sales_records ?? "—") },
  ];

  const columns: string[] = page === "Inventory" ? ["batch_id", "product_name", "category_product", "quantity_remaining", "expiry_date", "days_to_expiry"]
    : page === "Sales History" ? ["sale_id", "sold_at", "product_name", "quantity_sold", "unit_selling_price", "total_amount"]
    : page === "Demand Forecast" ? ["product_name", "category", "stock", "daily_rate", "forecast_demand", "projected_stock", "status"]
    : page === "Expiry Risk" ? ["batch_id", "product_name", "category_product", "quantity_remaining", "expiry_date", "days_to_expiry", "risk_level"]
    : page === "Recommendations" ? ["batch_id", "product_name", "quantity_remaining", "days_to_expiry", "priority", "recommendation", "reason"]
    : ["waste_id", "recorded_at", "batch_id", "product_name", "category", "quantity_wasted", "reason", "total_cost"];

  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><p className="text-xs font-semibold uppercase tracking-wider text-primary">LIVE BACKEND DATA</p><h2 className="mt-1 text-xl font-bold">{heading}</h2></div>
      <button onClick={() => setRefreshKey(v => v + 1)} className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm hover:bg-muted"><RefreshCw className="h-4 w-4"/>Refresh</button>
    </div>
    {error && <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
    {message && <div className="rounded-xl border border-green-200 bg-green-50 p-3 text-sm text-green-800">{message}</div>}
    {loading ? <p className="py-10 text-center text-sm text-muted-foreground">Loading from ShelfIQ backend…</p> : <>
      <div className="grid gap-3 sm:grid-cols-3">{cards.map(c => <div key={c.label} className="rounded-xl border border-border bg-card p-4"><p className="text-sm text-muted-foreground">{c.label}</p><p className="mt-1 text-2xl font-bold">{c.value}</p></div>)}</div>

      {page === "Sales History" && <form onSubmit={recordSale} className="grid gap-3 rounded-xl border border-border bg-muted/30 p-4 md:grid-cols-4">
        <div className="md:col-span-4"><h3 className="font-semibold">Record a sale</h3><p className="text-xs text-muted-foreground">Saving a sale also reduces the selected batch's available stock.</p></div>
        <select required value={batchId} onChange={e => setBatchId(e.target.value)} className="rounded-lg border border-border bg-card px-3 py-2 text-sm"><option value="">Select batch</option>{inventory.filter(r => Number(r.quantity_remaining) > 0).map(r => <option key={r.batch_id} value={r.batch_id}>#{r.batch_id} · {r.product_name} ({r.quantity_remaining} available)</option>)}</select>
        <input required min="1" type="number" value={quantity} onChange={e => setQuantity(e.target.value)} placeholder="Quantity sold" className="rounded-lg border border-border bg-card px-3 py-2 text-sm"/>
        <input min="0" step="0.01" type="number" value={salePrice} onChange={e => setSalePrice(e.target.value)} placeholder="Unit price (optional)" className="rounded-lg border border-border bg-card px-3 py-2 text-sm"/>
        <button disabled={saving || !batchId} className="rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-50">{saving ? "Saving…" : "Record sale"}</button>
      </form>}

      {page === "Waste Reports" && <form onSubmit={recordWaste} className="grid gap-3 rounded-xl border border-border bg-muted/30 p-4 md:grid-cols-3">
        <div className="md:col-span-3"><h3 className="font-semibold">Record a waste disposal</h3><p className="text-xs text-muted-foreground">This creates an actual disposal record and deducts the quantity from inventory. Dataset-simulated waste remains separate.</p></div>
        <select required value={batchId} onChange={e => setBatchId(e.target.value)} className="rounded-lg border border-border bg-card px-3 py-2 text-sm"><option value="">Select batch</option>{inventory.filter(r => Number(r.quantity_remaining) > 0).map(r => <option key={r.batch_id} value={r.batch_id}>#{r.batch_id} · {r.product_name} ({r.quantity_remaining} available)</option>)}</select>
        <input required min="1" type="number" value={quantity} onChange={e => setQuantity(e.target.value)} placeholder="Quantity wasted" className="rounded-lg border border-border bg-card px-3 py-2 text-sm"/>
        <input required maxLength={250} value={wasteReason} onChange={e => setWasteReason(e.target.value)} placeholder="Reason for disposal" className="rounded-lg border border-border bg-card px-3 py-2 text-sm"/>
        <button disabled={saving || !batchId} className="rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-50 md:col-span-3">{saving ? "Saving…" : "Record disposal"}</button>
      </form>}

      {page === "Inventory" && <div className="rounded-xl border border-border p-4"><h3 className="font-semibold">Update stock quantity</h3><p className="mb-3 text-xs text-muted-foreground">Enter a new remaining quantity for a batch and save it.</p><div className="grid gap-2 sm:grid-cols-2">{rows.slice(0, 8).map(r => <div key={r.batch_id} className="flex items-center gap-2 rounded-lg bg-muted/30 p-2"><span className="min-w-0 flex-1 truncate text-sm">#{r.batch_id} · {r.product_name}</span><input aria-label={`Stock for batch ${r.batch_id}`} type="number" min="0" value={stockEdits[r.batch_id] ?? String(r.quantity_remaining)} onChange={e => setStockEdits(v => ({ ...v, [r.batch_id]: e.target.value }))} className="w-20 rounded border border-border bg-card px-2 py-1 text-sm"/><button onClick={() => updateStock(Number(r.batch_id))} className="rounded bg-primary px-3 py-1 text-xs text-primary-foreground">Save</button></div>)}</div></div>}

      {page === "Demand Forecast" && <><p className="text-xs text-muted-foreground">{data.method}</p>{data.has_demand_inputs === false && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">No positive recent-sales rates are present. Forecast quantities will be zero until sales-rate data is supplied.</p>}<div className="h-72 rounded-xl border border-border p-3"><ResponsiveContainer width="100%" height="100%"><BarChart data={rows.slice(0, 20)}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="product_name" tick={{fontSize:10}} interval={0} angle={-20} textAnchor="end" height={65}/><YAxis allowDecimals={false}/><Tooltip/><Bar dataKey="forecast_demand" name="Forecast demand" fill="#4b2460" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer></div></>}

      {page === "Waste Reports" && <><p className="text-xs text-muted-foreground">{data.data_note}</p><div className="h-64 rounded-xl border border-border p-3"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.by_category || []}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="category"/><YAxis allowDecimals={false}/><Tooltip/><Bar dataKey="recorded_waste_units" name="Recorded waste" fill="#4b2460" radius={[5,5,0,0]}/><Bar dataKey="simulated_waste_units" name="Dataset simulated" fill="#a78bba" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer></div></>}

      {page === "Model Metrics" && <div className="space-y-4"><div className="rounded-xl border border-border bg-muted/20 p-4"><div className="flex items-center gap-2 font-semibold">{data.model_artifacts_available ? <CheckCircle2 className="h-5 w-5 text-green-700"/> : <AlertCircle className="h-5 w-5 text-amber-600"/>}{data.status}</div><p className="mt-2 text-sm text-muted-foreground">{data.note}</p>{Array.isArray(data.artifacts) && data.artifacts.length > 0 && <ul className="mt-3 list-inside list-disc text-sm">{data.artifacts.map((a: string) => <li key={a}>{a}</li>)}</ul>}</div>{data.evaluation_metrics?.models && <div className="grid gap-4 md:grid-cols-2"><div className="rounded-xl border border-border p-4"><h3 className="font-semibold">Stockout classifier · Random Forest</h3><div className="mt-3 grid grid-cols-2 gap-3 text-sm">{Object.entries(data.evaluation_metrics.models.stockout_classifier.metrics).map(([key, value]) => <div key={key}><p className="capitalize text-muted-foreground">{key.replaceAll("_", " ")}</p><p className="text-lg font-semibold">{String(value)}</p></div>)}</div></div><div className="rounded-xl border border-border p-4"><h3 className="font-semibold">Demand forecast · Random Forest Regressor</h3><div className="mt-3 grid grid-cols-2 gap-3 text-sm">{Object.entries(data.evaluation_metrics.models.demand_forecast.metrics).map(([key, value]) => <div key={key}><p className="capitalize text-muted-foreground">{key.replaceAll("_", " ")}</p><p className="text-lg font-semibold">{String(value)}</p></div>)}</div></div><p className="text-xs text-muted-foreground md:col-span-2">Dataset: {data.evaluation_metrics.dataset} · {data.evaluation_metrics.dataset_rows} rows · {data.evaluation_metrics.train_test_split} split. These are holdout evaluation metrics, not live production monitoring values.</p></div>}</div>}

      {page === "Settings" && <div className="rounded-xl border border-border p-4"><h3 className="font-semibold">Backend connection</h3><p className="mt-2 text-sm text-muted-foreground">API base: {API}</p><p className="mt-1 text-sm text-muted-foreground">Database status is checked live by the backend. Environment secrets are not displayed here.</p></div>}

      {page !== "Settings" && page !== "Model Metrics" && page !== "Waste Reports" && <div className="overflow-x-auto rounded-xl border border-border"><table className="w-full min-w-[700px] text-left text-sm"><thead className="bg-muted/60"><tr>{columns.map(c => <th key={c} className="px-3 py-3 font-semibold capitalize">{c.replaceAll("_", " ")}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={row.sale_id || row.batch_id || row.product_id || index} className="border-t border-border">{columns.map(c => <td key={c} className="px-3 py-3">{c === "total_amount" || c === "unit_selling_price" ? money(row[c]) : c === "priority" || c === "risk_level" ? <span className="rounded-full bg-muted px-2 py-1 text-xs">{cell(row[c])}</span> : cell(row[c])}</td>)}</tr>)}</tbody></table>{rows.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">No records are available yet.</p>}</div>}
    </>}
  </div>;
}
