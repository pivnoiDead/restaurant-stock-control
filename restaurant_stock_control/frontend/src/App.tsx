import React, { useEffect, useState, useCallback } from "react";

const API = "/api";

type Tab = "dashboard" | "stock" | "stop" | "hot" | "orders" | "analytics" | "generator";

export default function App() {
  const [tab, setTab] = useState<Tab>("dashboard");
  const [dashboard, setDashboard] = useState<any>(null);
  const [stock, setStock] = useState<any[]>([]);
  const [stopList, setStopList] = useState<any[]>([]);
  const [hotOffers, setHotOffers] = useState<any[]>([]);
  const [orders, setOrders] = useState<any[]>([]);
  const [analytics, setAnalytics] = useState<any>(null);
  const [connected, setConnected] = useState(false);

  const fetchAll = useCallback(async () => {
    try {
      const [d, s, st, h, o, a] = await Promise.all([
        fetch(`${API}/dashboard`).then(r => r.json()),
        fetch(`${API}/stock`).then(r => r.json()),
        fetch(`${API}/stop-list`).then(r => r.json()),
        fetch(`${API}/hot-offers`).then(r => r.json()),
        fetch(`${API}/orders`).then(r => r.json()),
        fetch(`${API}/analytics`).then(r => r.json()),
      ]);
      setDashboard(d); setStock(s); setStopList(st); setHotOffers(h);
      setOrders(o); setAnalytics(a);
    } catch (e) { console.error(e); }
  }, []);

  useEffect(() => {
    fetchAll();
    const es = new EventSource(`${API}/events`);
    es.addEventListener("tick", (ev: any) => {
      try {
        const data = JSON.parse(ev.data);
        setStock(data.stock);
        setStopList(data.stop_list);
        setHotOffers(data.hot_offers);
        setDashboard(data.dashboard);
        setConnected(true);
      } catch {}
    });
    es.onerror = () => setConnected(false);
    return () => es.close();
  }, [fetchAll]);

  const nav: { id: Tab; label: string }[] = [
    { id: "dashboard", label: "Дашборд" },
    { id: "stock", label: "Остатки и партии" },
    { id: "stop", label: "Стоп-лист" },
    { id: "hot", label: "Горячие предложения" },
    { id: "orders", label: "Заказы" },
    { id: "analytics", label: "Аналитика" },
    { id: "generator", label: "Генератор событий" },
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <h1>ФЛАГМАН</h1>
        <p>Мониторинг остатков, сроков годности и стоп-листов</p>
        <div className="nav">
          {nav.map(n => (
            <button key={n.id} className={tab === n.id ? "active" : ""} onClick={() => setTab(n.id)}>
              {n.label}
            </button>
          ))}
        </div>
        <div style={{ marginTop: 20 }}>
          <span className="badge">{connected ? "● realtime" : "○ offline"}</span>
        </div>
      </aside>

      <main className="main">
        <div className="header">
          <h2>{nav.find(n => n.id === tab)?.label}</h2>
          <button className="btn btn-secondary" onClick={fetchAll}>Обновить</button>
        </div>

        {tab === "dashboard" && <Dashboard data={dashboard} />}
        {tab === "stock" && <Stock stock={stock} onRefresh={fetchAll} />}
        {tab === "stop" && <StopList list={stopList} />}
        {tab === "hot" && <HotOffers list={hotOffers} />}
        {tab === "orders" && <Orders orders={orders} onRefresh={fetchAll} />}
        {tab === "analytics" && <Analytics data={analytics} />}
        {tab === "generator" && <Generator onDone={fetchAll} />}
      </main>
    </div>
  );
}

function Dashboard({ data }: { data: any }) {
  if (!data) return <div className="empty">Загрузка...</div>;
  return (
    <>
      <div className="grid grid-4">
        <div className="card">
          <div className="kpi">{data.total_batches}</div>
          <div className="kpi-label">Активных партий</div>
        </div>
        <div className="card">
          <div className="kpi">{data.total_quantity}</div>
          <div className="kpi-label">Всего на складе (ед.)</div>
        </div>
        <div className="card">
          <div className="kpi" style={{ color: "var(--warn)" }}>{data.expiring_soon.length}</div>
          <div className="kpi-label">Скоро истекают (≤2 дн.)</div>
        </div>
        <div className="card">
          <div className="kpi" style={{ color: "var(--danger)" }}>{data.stop_list_count}</div>
          <div className="kpi-label">Блюд в стоп-листе</div>
        </div>
        <div className="card">
          <div className="kpi" style={{ color: "var(--ok)" }}>{data.hot_offers_count}</div>
          <div className="kpi-label">Горячих предложений</div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <h3>Истекающие партии</h3>
        {data.expiring_soon.length === 0 ? (
          <div className="empty">Нет продуктов с истекающим сроком годности</div>
        ) : (
          <table>
            <thead>
              <tr><th>Продукт</th><th>Количество</th><th>Осталось дней</th><th>Срок</th></tr>
            </thead>
            <tbody>
              {data.expiring_soon.map((b: any, i: number) => (
                <tr key={i}>
                  <td>{b.product_name}</td>
                  <td>{b.quantity}</td>
                  <td>
                    <span className={`tag ${b.days_left <= 1 ? "tag-danger" : "tag-warn"}`}>
                      {b.days_left} дн.
                    </span>
                  </td>
                  <td className="muted">{new Date(b.expires_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

function Stock({ stock, onRefresh }: { stock: any[]; onRefresh: () => void }) {
  const [showSupply, setShowSupply] = useState(false);
  const [number, setNumber] = useState("");
  const [product, setProduct] = useState("");
  const [qty, setQty] = useState("");
  const [days, setDays] = useState("");

  async function addSupply() {
    if (!number || !product || !qty || !days) return;
    await fetch(`${API}/supplies`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        number,
        batches: [{ product_name: product, quantity: Number(qty), shelf_life_days: Number(days) }],
      }),
    });
    setNumber(""); setProduct(""); setQty(""); setDays("");
    setShowSupply(false);
    onRefresh();
  }

  return (
    <>
      <div className="row" style={{ marginBottom: 16 }}>
        <button className="btn" onClick={() => setShowSupply(!showSupply)}>
          + Новая поставка
        </button>
        <span className="muted">Всего позиций: {stock.length}</span>
      </div>

      {showSupply && (
        <div className="card" style={{ marginBottom: 16 }}>
          <h3>Новая поставка (партия)</h3>
          <div className="row">
            <input placeholder="Номер поставки" value={number} onChange={e => setNumber(e.target.value)} />
            <input placeholder="Продукт" value={product} onChange={e => setProduct(e.target.value)} />
            <input placeholder="Количество" type="number" value={qty} onChange={e => setQty(e.target.value)} />
            <input placeholder="Срок хранения, дн." type="number" value={days} onChange={e => setDays(e.target.value)} />
            <button className="btn" onClick={addSupply}>Создать</button>
          </div>
        </div>
      )}

      <div className="grid grid-2">
        {stock.length === 0 && <div className="empty">Склад пуст</div>}
        {stock.map(item => (
          <div className="card" key={item.product_id}>
            <h3>{item.product_name} — {Number(item.total_quantity).toFixed(2)} ед.</h3>
            {item.batches.length === 0 ? (
              <div className="empty">Нет активных партий</div>
            ) : (
              <table>
                <thead>
                  <tr><th>Партия</th><th>Кол-во</th><th>Осталось</th><th>Статус</th></tr>
                </thead>
                <tbody>
                  {item.batches.map((b: any) => (
                    <tr key={b.id}>
                      <td className="muted">#{b.id}</td>
                      <td>{Number(b.quantity).toFixed(2)}</td>
                      <td>{b.days_left} дн.</td>
                      <td>
                        <span className={`tag ${b.days_left <= 1 ? "tag-danger" : b.days_left <= 2 ? "tag-warn" : "tag-ok"}`}>
                          {b.days_left <= 1 ? "Истекает" : b.days_left <= 2 ? "Внимание" : "OK"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        ))}
      </div>
    </>
  );
}

function StopList({ list }: { list: any[] }) {
  if (!list.length) return <div className="empty">Стоп-лист пуст — все блюда доступны</div>;
  return (
    <div className="grid grid-2">
      {list.map((d: any) => (
        <div className="card" key={d.dish_id}>
          <h3 style={{ color: "var(--danger)" }}>{d.dish_name}</h3>
          <table>
            <thead>
              <tr><th>Не хватает</th><th>Нужно</th><th>Есть</th></tr>
            </thead>
            <tbody>
              {d.missing.map((m: any, i: number) => (
                <tr key={i}>
                  <td>{m.product}</td>
                  <td>{m.required}</td>
                  <td style={{ color: "var(--danger)" }}>{m.available}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

function HotOffers({ list }: { list: any[] }) {
  if (!list.length) return <div className="empty">Нет рекомендаций</div>;
  return (
    <div className="grid grid-2">
      {list.map((h: any) => (
        <div className="card" key={h.dish_id}>
          <h3 style={{ color: "var(--ok)" }}>{h.dish_name}</h3>
          <div className="row" style={{ marginBottom: 8 }}>
            <span className="tag tag-ok">Приоритет: {h.priority}</span>
            {h.expires_in_days != null && (
              <span className="tag tag-warn">Срок: {h.expires_in_days} дн.</span>
            )}
          </div>
          <p className="muted" style={{ margin: 0 }}>{h.reason}</p>
        </div>
      ))}
    </div>
  );
}

function Orders({ orders, onRefresh }: { orders: any[]; onRefresh: () => void }) {
  const [items, setItems] = useState("Цезарь");
  const [qty, setQty] = useState("1");

  async function createOrder() {
    await fetch(`${API}/orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        items: [{ dish_name: items, quantity: Number(qty) }],
      }),
    });
    onRefresh();
  }

  return (
    <>
      <div className="card" style={{ marginBottom: 16 }}>
        <h3>Новый заказ</h3>
        <div className="row">
          <input placeholder="Блюдо" value={items} onChange={e => setItems(e.target.value)} />
          <input placeholder="Кол-во" type="number" value={qty} onChange={e => setQty(e.target.value)} />
          <button className="btn" onClick={createOrder}>Оформить</button>
        </div>
      </div>

      <div className="card">
        <h3>История заказов</h3>
        {orders.length === 0 ? <div className="empty">Заказов пока нет</div> : (
          <table>
            <thead>
              <tr><th>ID</th><th>Статус</th><th>Состав</th><th>Причина отказа</th><th>Время</th></tr>
            </thead>
            <tbody>
              {orders.map((o: any) => (
                <tr key={o.id}>
                  <td>#{o.id}</td>
                  <td>
                    <span className={`tag ${o.status === "accepted" ? "tag-ok" : "tag-danger"}`}>
                      {o.status === "accepted" ? "Принят" : "Отклонён"}
                    </span>
                  </td>
                  <td>{o.items.map((i: any) => `${i.dish} ×${i.quantity}`).join(", ")}</td>
                  <td className="muted">{o.reason || "—"}</td>
                  <td className="muted">{new Date(o.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

function Analytics({ data }: { data: any }) {
  if (!data) return <div className="empty">Загрузка...</div>;
  return (
    <div className="grid grid-2">
      <div className="card">
        <h3>Списано просроченной продукции</h3>
        <div className="kpi" style={{ color: "var(--danger)" }}>{data.total_spoiled}</div>
        <table style={{ marginTop: 12 }}>
          <thead><tr><th>Продукт</th><th>Списано</th></tr></thead>
          <tbody>
            {data.spoiled_by_product.map((r: any, i: number) => (
              <tr key={i}><td>{r.product}</td><td>{r.quantity}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>Дефицитные ингредиенты</h3>
        {data.deficit_ingredients.length === 0 ? (
          <div className="empty">Дефицита нет</div>
        ) : (
          <table>
            <thead><tr><th>Продукт</th><th>Нужно</th><th>Есть</th></tr></thead>
            <tbody>
              {data.deficit_ingredients.map((r: any, i: number) => (
                <tr key={i}>
                  <td>{r.product}</td>
                  <td>{r.need_per_all_dishes}</td>
                  <td style={{ color: "var(--danger)" }}>{r.available}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function Generator({ onDone }: { onDone: () => void }) {
  async function gen(kind: string) {
    await fetch(`${API}/generator/${kind}`, { method: "POST" });
    onDone();
  }
  return (
    <div className="card">
      <h3>Эмуляция внешних событий</h3>
      <p className="muted">
        Генератор создаёт случайные поставки и заказы для демонстрации realtime-обновлений.
      </p>
      <div className="row">
        <button className="btn" onClick={() => gen("supply")}>Сгенерировать поставку</button>
        <button className="btn btn-secondary" onClick={() => gen("order")}>Сгенерировать заказ</button>
      </div>
    </div>
  );
}