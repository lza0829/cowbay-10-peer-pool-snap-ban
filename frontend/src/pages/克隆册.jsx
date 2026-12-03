import React, { useEffect, useMemo, useState } from "react";
import { get, post } from "../api.js";
import Table from "../Table.jsx";

export default function 克隆册() {
  const [rows, setRows] = useState([]);
  const [快照, set快照] = useState([]);
  const [护照, set护照] = useState([]);
  const [核证, set核证] = useState(null);
  const [选快照, set选快照] = useState("");
  const [错, set错] = useState("");
  const [回执, set回执] = useState("");

  const 刷 = async () => {
    set错("");
    const [册, 簿, 照, 核] = await Promise.all([
      get("/克隆册"),
      get("/快照簿"),
      get("/池护照"),
      get("/池核证"),
    ]);
    setRows(册);
    set快照(簿);
    set护照(照);
    set核证(核);
    set选快照((旧) => 旧 || 簿[0]?.快照号 || "");
  };
  useEffect(() => {
    刷().catch((e) => set错(String(e)));
  }, []);

  const 执行 = async (入口, 标签) => {
    if (!选快照) {
      set错("无可用快照");
      return;
    }
    try {
      set错("");
      set回执("");
      const j = await post(入口, { 快照号: 选快照 });
      set回执(`${标签}成功：${j.卷号 || j.克隆号 || ""}（池号=${j.池号 || "-"}，护照=${j.护照号 || "-"}）`);
      await 刷();
    } catch (e) {
      set错(String(e));
      await 刷().catch(() => {});
    }
  };

  const 本池快照 = useMemo(() => 快照.filter((x) => (x.池号 || "本池") === "本池"), [快照]);

  return (
    <div className="卡">
      <h2>克隆册 · 池护照闸</h2>
      <p>
        入口拆开：<b>本池克隆启卷</b> 要求来源快照池域=本池且核到池护照（池号/来源快照/护照号）；
        <b>邻池快照启卷</b> 跨池必红并记 foreign-pool-clone。克隆卷号带本池前缀，册/卷册池域/快照簿同动。
      </p>
      {错 && <p className="错">{错}</p>}
      {回执 && <p className="ok">{回执}</p>}
      <div className="钮行">
        <select value={选快照} onChange={(e) => set选快照(e.target.value)} style={{ minWidth: 280 }}>
          {快照.map((s) => (
            <option key={s.快照号} value={s.快照号}>
              {s.池号 || "本池"} ｜ {s.快照号} ｜ {s.态}
            </option>
          ))}
        </select>
        <button className="主" onClick={() => 执行("/本池克隆启卷", "本池克隆绿")}>
          本池克隆启卷
        </button>
        <button onClick={() => 执行("/邻池快照启卷", "邻池启卷")}>邻池快照启卷（应红）</button>
        <button onClick={() => 刷().catch((e) => set错(String(e)))}>刷新</button>
      </div>
      {核证 && (
        <div className="格">
          <div className="项">
            池核对位
            <b>{核证.池核对位}</b>
          </div>
          <div className="项">
            本池有效护照
            <b>{核证.护照有无?.本池有效护照数 ?? 0}</b>
          </div>
          <div className="项">
            克隆卷池前缀
            <b>{(核证.克隆卷池前缀 || []).join(",") || "—"}</b>
          </div>
          <div className="项">
            越界邻池数
            <b>{核证.克隆册越界邻池数}</b>
          </div>
          <div className="项">
            邻串日志
            <b>{核证.邻串日志数}</b>
          </div>
        </div>
      )}
      <h3>克隆册（池前缀对拍）</h3>
      <Table rows={rows} />
      <h3>池护照样张（可按池号过滤见接口 /池护照?池号=本池）</h3>
      <Table rows={护照} />
      <p className="牌骨">本池可克隆快照：{本池快照.map((s) => s.快照号).join("、") || "无"}；邻池固定哨兵快照：FOREIGN-SNAP。</p>
    </div>
  );
}
