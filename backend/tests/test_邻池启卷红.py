# -*- coding: utf-8 -*-
"""交付测试二：邻池快照启卷必须红——无护照/半写/护照串池/交错对撞败方均不得绿。

核心断言 helper：``assert_邻池快照禁克隆``（服务层与脚本共用同一闸）。
运行：cd backend && python -m pytest tests/test_邻池启卷红.py -v
文件名与「跨卷串层禁」题错开：本文件只咬跨池克隆启卷（foreign pool start）。
"""
import sys
import subprocess
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
_REPO = _BACKEND.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def 池境(tmp_path, monkeypatch):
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


def test_assert_邻池快照禁克隆_无护照即红(池境):
    """pool_clone_foreign：FOREIGN-SNAP 护照栏空；assert_邻池快照禁克隆 与 HTTP 双红，错码池护照空。"""
    _铺(池境, "pool_clone_foreign")
    client, L, 连接 = 池境["client"], 池境["L"], 池境["连接"]

    c = 连接()
    try:
        核 = L.assert_邻池快照禁克隆(c, "FOREIGN-SNAP")
        assert 核["红"] is True
        assert 核["错码"] == "池护照空"
        assert 核["日志键"] == "foreign-pool-clone"
        assert 核["克隆册增量"] == 0
    finally:
        c.close()

    r = client.post("/邻池快照启卷", json={"快照号": "FOREIGN-SNAP"})
    assert r.status_code == 400
    j = r.json()
    assert j["错码"] == "池护照空"
    assert j["日志键"] == "foreign-pool-clone"
    assert "池护照空" in j["detail"]

    # 本池入口打邻池快照同样红
    r2 = client.post("/本池克隆启卷", json={"快照号": "FOREIGN-SNAP"})
    assert r2.status_code == 400 and r2.json()["错码"] == "池护照空"

    # 红路径不落任何克隆册/克隆卷
    assert client.get("/克隆册").json() == []
    卷 = client.get("/卷册").json()
    assert all(v["态"] != "克隆" for v in 卷)
    assert all("邻池" not in v["卷号"] or v["池域"] == "邻池" for v in 卷)

    # 邻串日志键可核
    日志 = client.get("/邻串日志", params={"键": "foreign-pool-clone"}).json()
    assert len(日志) >= 3
    assert all(x["键"] == "foreign-pool-clone" and x["快照号"] == "FOREIGN-SNAP" for x in 日志)


def test_带邻池护照池号相符仍禁_抽护照后须红(池境):
    """pool_foreign_start：邻池有效护照且池号相符 → 邻池快照禁串落败（文案可断言）；抽护照后 → 池护照空。"""
    _铺(池境, "pool_foreign_start")
    client, L, 连接 = 池境["client"], 池境["L"], 池境["连接"]

    r = client.post("/邻池快照启卷", json={"快照号": "FOREIGN-SNAP"})
    assert r.status_code == 400
    j = r.json()
    assert j["错码"] == "邻池快照禁串"
    assert j["日志键"] == "foreign-pool-clone"
    文案 = j["detail"]
    for 词 in ("邻池快照禁串落败", "FOREIGN-SNAP", "邻池"):
        assert 词 in 文案, f"落败文案缺 {词}: {文案}"

    c = 连接()
    try:
        核 = L.assert_邻池快照禁克隆(c, "FOREIGN-SNAP")
        assert 核["红"] and 核["错码"] == "邻池快照禁串"
        assert "邻池快照禁串落败" in 核["落败文案"]
        assert L.抽掉护照(c, "FOREIGN-SNAP") == 1
    finally:
        c.close()

    # 抽护照后再邻池启卷须红，且错码退为池护照空
    r2 = client.post("/邻池快照启卷", json={"快照号": "FOREIGN-SNAP"})
    assert r2.status_code == 400
    assert r2.json()["错码"] == "池护照空"

    assert client.get("/克隆册").json() == []
    日志 = client.get("/邻串日志").json()
    assert {"邻池快照禁串", "池护照空"} <= {x["错码"] for x in 日志}


def test_护照半写不得拉起假本池绿(池境):
    """pool_passport_half：半写残护照是唯一凭证时，本池克隆必须红，且不得落册。"""
    _铺(池境, "pool_passport_half")
    client, L, 连接 = 池境["client"], 池境["L"], 池境["连接"]

    r = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-HALF"})
    assert r.status_code == 400
    assert r.json()["错码"] == "池护照空"
    assert "半写" in r.json()["detail"]

    c = 连接()
    try:
        with pytest.raises(L.池禁异常) as ei:
            L.本池克隆启卷(c, "SNAP-LOCAL-HALF")
        assert ei.value.错码 == "池护照空"
        assert c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM 卷册 WHERE 态='克隆'").fetchone()[0] == 0
    finally:
        c.close()


def test_邻池护照串本池必红且不抬克隆册(池境):
    """pool_foreign_passport_cross：串池护照 / 显式邻池护照号均拒；正规本池护照仍可绿。"""
    _铺(池境, "pool_foreign_passport_cross")
    client = 池境["client"]

    # 护照把本池快照绑到邻池池号：凭证池号 vs 快照池域列冲突
    r1 = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-CROSS"})
    assert r1.status_code == 400
    assert r1.json()["错码"] == "池护照池号不符"
    assert "池号不符" in r1.json()["detail"]

    # 显式拿邻池护照号打另一个本池快照：未绑定，拒
    r2 = client.post(
        "/本池克隆启卷",
        json={"快照号": "SNAP-LOCAL-OKC", "护照号": "池照-FOREIGN-CROSS"},
    )
    assert r2.status_code == 400
    assert r2.json()["错码"] == "池护照空"

    # 攻击后本池克隆册仍空，对拍表无行
    assert client.get("/克隆册").json() == []
    assert client.get("/克隆册池前缀对拍").json() == []

    # 未被串扰的真本池护照绿灯可点验
    r3 = client.post("/本池克隆启卷", json={"快照号": "SNAP-LOCAL-OKC"})
    assert r3.status_code == 200, r3.text
    j3 = r3.json()
    assert j3["绿"] is True and j3["护照号"] == "池照-LOCALOKC"
    assert j3["卷号"].startswith("本池-克卷-")

    册 = client.get("/克隆册").json()
    assert len(册) == 1 and 册[0]["池前缀"] == "本池"
    对拍 = client.get("/克隆册池前缀对拍").json()
    assert len(对拍) == 1 and 对拍[0]["核对结论"] == "对拍通过"

    日志 = client.get("/邻串日志", params={"键": "foreign-pool-clone"}).json()
    assert len(日志) == 2
    assert all(x["键"] == "foreign-pool-clone" for x in 日志)


def test_本池克隆与邻池启卷交错_败方不绿(池境):
    """pool_clone_foreign_interleave：按夹具交错序列逐步断言；收口顺序=先邻红再本绿。"""
    data = _铺(池境, "pool_clone_foreign_interleave")
    client = 池境["client"]

    绿数 = 0
    红数 = 0
    for 步 in data["交错序列"]:
        body = {"快照号": 步["快照号"]}
        if 步.get("护照号"):
            body["护照号"] = 步["护照号"]
        r = client.post(步["入口"], json=body)
        if 步["应"] == "红":
            红数 += 1
            assert r.status_code == 400, (步, r.text)
            assert r.json()["错码"] == 步["错码"]
            assert r.json()["日志键"] == "foreign-pool-clone"
        else:
            绿数 += 1
            assert r.status_code == 200, (步, r.text)
            assert r.json()["绿"] is True
            assert r.json()["克隆卷池前缀"] == "本池"

    assert 红数 == 3 and 绿数 == 2
    册 = client.get("/克隆册").json()
    assert len(册) == 绿数
    assert all(row["池前缀"] == "本池" for row in 册)
    assert not any("邻池" in row["卷号"] for row in 册)
    核 = client.get("/池核证").json()
    assert 核["池核对位"] == "通过"
    assert 核["克隆册越界邻池数"] == 0


def test_交付对撞脚本端到端收口(池境):
    """scripts/本邻池克隆对撞.py 必须可独立运行：先邻池红、再本池绿，对撞败方不绿，退出码 0。"""
    脚本 = _REPO / "scripts" / "本邻池克隆对撞.py"
    assert 脚本.exists(), 脚本
    p = subprocess.run(
        [sys.executable, str(脚本)],
        cwd=str(_REPO),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert p.returncode == 0, f"脚本失败:\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}"
    assert "全部通过" in p.stdout, p.stdout[-2000:]
    assert "foreign-pool-clone" in (p.stdout + p.stderr)
    # 单独交付的对拍表与护照样张已落盘
    assert (_REPO / "交付" / "克隆册池前缀对拍表.csv").exists()
    assert (_REPO / "交付" / "池护照样张.csv").exists()
