# -*- coding: utf-8 -*-
"""交付测试一：本池克隆启卷必须绿，且池护照 / 池前缀 / 四账对拍全部点验通过。

文件名与「跨卷串层禁」题错开：本文件只咬跨池克隆启卷（pool clone）。
运行：cd backend && python -m pytest tests/test_本池克隆绿.py -v
"""
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:  # 允许从仓库根或任意 cwd 调 pytest
    sys.path.insert(0, str(_BACKEND))

import sqlite3  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def 池境(tmp_path, monkeypatch):
    """每个用例一个独立库：重定向 app.db 路径，建池域 schema，返回 HTTP 客户端与装载器。"""
    monkeypatch.setenv("数据目录", str(tmp_path))
    import app.db as dbmod

    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"

    from app.db import 连接
    from app.main import app
    from app.modules import 邻池快照禁串 as L

    c = 连接()
    L.确保池域(c)
    c.close()
    return {"client": TestClient(app), "L": L, "连接": 连接, "tmp": tmp_path}


def _铺(境, 夹具名):
    c = 境["连接"]()
    try:
        return 境["L"].铺夹具(c, 夹具名)
    finally:
        c.close()


def test_pool_clone_ok_本池克隆绿灯可点验(池境):
    """pool_clone_ok：本池快照 + 有效池照 → 绿灯；池号/护照号/卷池前缀/核对点齐。"""
    _铺(池境, "pool_clone_ok")
    client, L = 池境["client"], 池境["L"]

    r = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-OK"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["绿"] is True and j["ok"] is True
    assert j["池号"] == "本池"
    assert j["克隆卷池前缀"] == "本池"
    assert j["护照号"].startswith("池照"), j["护照号"]
    assert j["护照号"] == "池照-LOCALOK01"
    assert j["卷号"].startswith("本池-克卷-"), j["卷号"]
    assert len(j["核对点"]) == 4

    # 克隆册：全部本池前缀，不得冒出邻池前缀卷号
    册 = client.get("/克隆册").json()
    assert len(册) == 1
    assert 册[0]["池前缀"] == "本池"
    assert all(row["池前缀"] == "本池" for row in 册)
    assert not any("邻池" in str(row.get("卷号", "")) for row in 册)

    # 卷册池域同动
    卷 = {v["卷号"]: v for v in client.get("/卷册").json()}
    assert 卷[j["卷号"]]["池域"] == "本池"
    assert 卷[j["卷号"]]["态"] == "克隆"

    # 快照簿池号权威列 + 引用数同动
    快 = {s["快照号"]: s for s in client.get("/快照簿").json()}
    assert 快["SNAP-LOCAL-OK"]["池号"] == "本池"
    assert 快["SNAP-LOCAL-OK"]["引用数"] == 1

    # 池护照表可核到（池号、来源快照、护照号三要素）
    照 = client.get("/池护照", params={"池号": "本池"}).json()
    assert any(p["护照号"] == "池照-LOCALOK01" and p["来源快照"] == "SNAP-LOCAL-OK"
              and p["池号"] == "本池" and p["态"] == "有效" for p in 照)
    assert client.get("/池护照", params={"池号": "邻池"}).json() == []

    # 核证吐池号 / 护照有无 / 克隆卷池前缀 / 核对点
    核 = client.get("/池核证").json()
    assert 核["池号"] == "本池"
    assert 核["护照有无"]["本池有效"] is True
    assert 核["克隆卷池前缀"] == ["本池"]
    assert 核["克隆册越界邻池数"] == 0
    assert all(p["过"] for p in 核["核对点"])
    assert 核["池核对位"] == "通过"

    # 影卷核同票通过（主链核对不被池域改动破坏）
    影核 = client.get("/影卷核").json()
    assert 影核["核对位"] == "通过", 影核
    assert 影核["池核证"]["池核对位"] == "通过"

    # 克隆册池前缀对拍表（单独交付物的接口同源）
    对拍 = client.get("/克隆册池前缀对拍").json()
    assert len(对拍) == 1
    row = 对拍[0]
    assert row["克隆册池前缀"] == row["卷册池域"] == row["快照簿池号"] == "本池"
    assert row["护照池号"] == "本池" and row["护照号"] == "池照-LOCALOK01"
    assert row["前缀一致"] == "是" and row["核对结论"] == "对拍通过"


def test_护照样张按池号过滤(池境):
    """池护照样张 ?池号= 过滤；服务层样张函数同契约。"""
    _铺(池境, "pool_foreign_passport_cross")
    client, L, 连接 = 池境["client"], 池境["L"], 池境["连接"]

    本池照 = client.get("/池护照", params={"池号": "本池"}).json()
    assert [p["护照号"] for p in 本池照] == ["池照-LOCALOKC"]
    assert all(p["池号"] == "本池" for p in 本池照)

    邻池照 = client.get("/池护照", params={"池号": "邻池"}).json()
    assert {p["护照号"] for p in 邻池照} == {"池照-CROSS-WIRE", "池照-FOREIGN-CROSS"}

    全部 = client.get("/池护照").json()
    assert len(全部) == 3

    c = 连接()
    try:
        assert {p["护照号"] for p in L.护照样张(c, "邻池")} == {
            "池照-CROSS-WIRE", "池照-FOREIGN-CROSS"}
    finally:
        c.close()


def test_护照不可手改_无编辑入口且库层触发器拒改(池境):
    """护照只能签发/清残，不能手改：无改护照路由；库层 BEFORE UPDATE 触发器 ABORT。"""
    _铺(池境, "pool_clone_ok")
    client, 连接 = 池境["client"], 池境["连接"]

    # 本池绿一次，留下有效护照
    r = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-OK"})
    assert r.status_code == 200

    # 不存在任何手改护照的 HTTP 入口
    assert client.post("/池护照改", json={"护照号": "池照-LOCALOK01", "池号": "邻池"}).status_code in (404, 405)
    assert client.put("/池护照/池照-LOCALOK01", json={"池号": "邻池"}).status_code in (404, 405)
    assert client.patch("/池护照/池照-LOCALOK01", json={"池号": "邻池"}).status_code in (404, 405)
    assert client.post("/池护照编辑", json={"护照号": "池照-LOCALOK01"}).status_code == 404

    # 直接改库也被触发器拒绝（RAISE(ABORT) 在本驱动下表现为 IntegrityError）
    c = 连接()
    try:
        with pytest.raises(sqlite3.DatabaseError, match="池护照不可手改"):
            c.execute("UPDATE 池护照 SET 池号='邻池' WHERE 护照号='池照-LOCALOK01'")
        c.rollback()
        照 = c.execute("SELECT 池号 FROM 池护照 WHERE 护照号='池照-LOCALOK01'").fetchone()
        assert 照["池号"] == "本池"
    finally:
        c.close()

    # 清残接口只删半写，不碰有效护照
    清 = client.post("/池护照清残").json()
    assert 清["清退数"] == 0 and 清["残留有效护照"] >= 1


def test_半截池护照清残后本池克隆单独绿(池境):
    """pool_passport_half：半写快照先红；清残删掉半写行；完好本池快照单独克隆绿。"""
    _铺(池境, "pool_passport_half")
    client = 池境["client"]

    红 = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-HALF"})
    assert 红.status_code == 400
    assert 红.json()["错码"] == "池护照空"
    assert "半写" in 红.json()["detail"]
    assert client.get("/克隆册").json() == []

    清 = client.post("/池护照清残").json()
    assert 清["ok"] is True
    assert 清["清退数"] >= 1
    assert "池照-HALF0001" in 清["清退护照"]
    assert 清["残留有效护照"] == 1

    绿 = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-OK"})
    assert 绿.status_code == 200, 绿.text
    j = 绿.json()
    assert j["绿"] is True and j["护照号"] == "池照-LOCALOK02"
    assert j["卷号"].startswith("本池-克卷-")

    册 = client.get("/克隆册").json()
    assert len(册) == 1 and 册[0]["池前缀"] == "本池"
    核 = client.get("/池核证").json()
    assert 核["池核对位"] == "通过" and 核["克隆册越界邻池数"] == 0


def test_主链旧入口自快照克隆在池闸下仍绿(池境):
    """回归：原 test_影卷栈 主链（演示快照→/自快照克隆）在池护照闸收敛后保持绿灯。"""
    client = 池境["client"]
    assert client.post("/演示清台").status_code == 200
    snap = client.post("/演示快照", json={"卷号": "卷甲"}).json()
    assert snap["快照号"] and str(snap.get("池照号", "")).startswith("池照")

    cl = client.post("/自快照克隆", json={"快照号": snap["快照号"]})
    assert cl.status_code == 200, cl.text
    j = cl.json()
    assert j["绿"] is True
    assert j["卷号"].startswith("本池-克卷-")
    assert j["护照号"].startswith("池照")

    核 = client.get("/影卷核").json()
    assert 核["核对位"] == "通过"
