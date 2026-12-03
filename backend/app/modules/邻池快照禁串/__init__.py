"""空桩实装：邻池快照禁串（跨池克隆启卷闸）。

权威架构（只留一条通道，册与列不双写权威）：
- 池域权威钉在来源快照池域列 ``快照簿.池号``：快照属于哪个池，只以该列为准。
- ``池护照`` 表是唯一护照凭证通道，护照三要素（池号、来源快照、护照号）必须
  齐全且 ``态='有效'``，并与快照池域列核对一致。
- ``克隆册.池前缀`` / ``卷册.池域`` 只是启卷落账的结果记录（本控制台恒为本池），
  不参与来源归属判定，不与快照池域列构成第二权威。

两个入口拆开：
- ``/本池克隆启卷``：本池快照 + 有效本池护照 → 绿，克隆卷带「本池」前缀。
- ``/邻池快照启卷``：以邻池快照为来源的启卷动作，必经同一核证闸；
  无护照/半写 → ``池护照空``；护照池号与快照池域不符 → ``池护照池号不符``；
  护照与快照同属邻池 → ``邻池快照禁串`` 落败，写 ``foreign-pool-clone`` 邻串日志。
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path

from app.modules import 影卷栈
from app.modules.影卷栈 import 现在, 新号

logger = logging.getLogger("cowbay.邻池快照禁串")

# ---- 域常量（核证吐字与断言都以这些字面量为准） ----
本池号 = "本池"
邻池号 = "邻池"
护照前缀 = "池照"
日志键 = "foreign-pool-clone"

错码_护照空 = "池护照空"
错码_池号不符 = "池护照池号不符"
错码_邻池禁串 = "邻池快照禁串"
错码_快照不存在 = "快照不存在"
错码_作废 = "作废快照不可克隆"

夹具目录 = Path(
    os.environ.get("预置目录")
    or (Path(__file__).resolve().parents[4] / "fixtures")
)
交付目录 = Path(__file__).resolve().parents[4] / "交付"


class 池禁异常(影卷栈.影卷异常):
    """跨池克隆启卷被拒。``错码`` 供路由与断言精确核对。"""

    def __init__(self, 文案: str, 错码: str = 错码_护照空, 池号: str = "", 护照号: str = ""):
        super().__init__(文案)
        self.错码 = 错码
        self.池号 = 池号 or ""
        self.护照号 = 护照号 or ""


def 红票内容(e: "池禁异常") -> dict:
    """路由层统一红票体：HTTP 400 + 结构化错码（邻串落败文案可断言）。"""
    return {
        "ok": False,
        "绿": False,
        "detail": str(e),
        "错码": e.错码,
        "池号": e.池号,
        "护照号": e.护照号,
        "日志键": 日志键,
    }


def 新护照号() -> str:
    return f"{护照前缀}-{uuid.uuid4().hex[:10]}"


# ----------------------------------------------------------------  schema

def _列存在(c, 表: str, 列: str) -> bool:
    return any(r["name"] == 列 for r in c.execute(f"PRAGMA table_info({表})").fetchall())


def 确保池域(c) -> None:
    """幂等建表/补列/禁改触发器。在 seed、夹具装载、路由入口调用。"""
    影卷栈.初始化(c)
    if not _列存在(c, "卷册", "池域"):
        c.execute("ALTER TABLE 卷册 ADD COLUMN 池域 TEXT NOT NULL DEFAULT '本池'")
    if not _列存在(c, "快照簿", "池号"):
        c.execute("ALTER TABLE 快照簿 ADD COLUMN 池号 TEXT NOT NULL DEFAULT '本池'")
    if not _列存在(c, "克隆册", "池前缀"):
        c.execute("ALTER TABLE 克隆册 ADD COLUMN 池前缀 TEXT NOT NULL DEFAULT '本池'")
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 池护照 (
  护照号 TEXT PRIMARY KEY,
  池号 TEXT NOT NULL DEFAULT '',
  来源快照 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '有效',
  记时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 邻串日志 (
  日志号 TEXT PRIMARY KEY,
  键 TEXT NOT NULL,
  池号 TEXT NOT NULL DEFAULT '',
  快照号 TEXT NOT NULL DEFAULT '',
  护照号 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '',
  落败文案 TEXT NOT NULL DEFAULT '',
  记时 TEXT NOT NULL
);
-- 护照不可手改：任何 UPDATE 直接被库层拒绝（清残只允许删半写残行）。
CREATE TRIGGER IF NOT EXISTS 池护照_禁手改 BEFORE UPDATE ON 池护照
BEGIN
  SELECT RAISE(ABORT, '池护照不可手改');
END;
"""
    )
    c.commit()


# ----------------------------------------------------------------  护照

def 发池护照(c, 池号: str, 来源快照: str, 态: str = "有效") -> str:
    护照号 = 新护照号()
    c.execute(
        "INSERT INTO 池护照(护照号,池号,来源快照,态,记时) VALUES(?,?,?,?,?)",
        (护照号, 池号, 来源快照, 态, 现在()),
    )
    c.commit()
    return 护照号


def 随快照签护照(c, 快照号: str) -> str | None:
    """主链打快照后为其补本池护照（同一池域通道，不另立权威）。"""
    确保池域(c)
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
    if not 快:
        return None
    池号 = 快["池号"] if "池号" in 快.keys() and 快["池号"] else 本池号
    已有 = c.execute(
        "SELECT 护照号 FROM 池护照 WHERE 来源快照=? AND 态='有效' LIMIT 1", (快照号,)
    ).fetchone()
    if 已有:
        return 已有["护照号"]
    return 发池护照(c, 池号, 快照号)


def _护照齐(照) -> bool:
    """三要素齐全且为有效签发态；半写/缺列一律不算核到。"""
    return (
        照 is not None
        and 照["态"] == "有效"
        and bool(照["护照号"])
        and bool(照["池号"])
        and bool(照["来源快照"])
    )


def 抽掉护照(c, 快照号: str) -> int:
    """测试/演练用：抽走某快照的全部护照（模拟护照栏被清空）。"""
    n = c.execute("SELECT COUNT(*) FROM 池护照 WHERE 来源快照=?", (快照号,)).fetchone()[0]
    c.execute("DELETE FROM 池护照 WHERE 来源快照=?", (快照号,))
    c.commit()
    return n


def 清残半写护照(c) -> dict:
    """清退半写/残缺护照残行；有效护照与正式凭证不动。"""
    确保池域(c)
    残 = c.execute(
        "SELECT 护照号 FROM 池护照 WHERE 态='半写' OR 池号='' OR 来源快照='' OR 护照号=''"
    ).fetchall()
    清退 = [r["护照号"] for r in 残]
    c.execute(
        "DELETE FROM 池护照 WHERE 态='半写' OR 池号='' OR 来源快照='' OR 护照号=''"
    )
    c.commit()
    return {
        "ok": True,
        "清退数": len(清退),
        "清退护照": 清退,
        "残留有效护照": c.execute(
            "SELECT COUNT(*) FROM 池护照 WHERE 态='有效' AND 池号<>'' AND 来源快照<>''"
        ).fetchone()[0],
    }


def 护照样张(c, 池号: str = "") -> list[dict]:
    """护照样张，可按池号过滤（``池号`` 精确匹配）。"""
    确保池域(c)
    if 池号:
        rows = c.execute(
            "SELECT * FROM 池护照 WHERE 池号=? ORDER BY 记时 DESC, 护照号", (池号,)
        ).fetchall()
    else:
        rows = c.execute("SELECT * FROM 池护照 ORDER BY 记时 DESC, 护照号").fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------------------  邻串日志

def _记邻串(c, *, 快照号: str, 池号: str, 护照号: str, 错码: str, 文案: str) -> None:
    c.execute(
        "INSERT INTO 邻串日志(日志号,键,池号,快照号,护照号,错码,落败文案,记时) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (新号("邻记"), 日志键, 池号 or "", 快照号 or "", 护照号 or "", 错码, 文案, 现在()),
    )
    c.commit()
    logger.warning("%s | %s | %s", 日志键, 错码, 文案)


def 邻串日志列表(c, 键: str = "") -> list[dict]:
    确保池域(c)
    if 键:
        rows = c.execute(
            "SELECT * FROM 邻串日志 WHERE 键=? ORDER BY 记时 DESC, 日志号", (键,)
        ).fetchall()
    else:
        rows = c.execute("SELECT * FROM 邻串日志 ORDER BY 记时 DESC, 日志号").fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------------------  核证闸（唯一权威通道）

def _核护照(c, 快, 护照号: str):
    快照号 = 快["快照号"]
    if 护照号:
        照 = c.execute("SELECT * FROM 池护照 WHERE 护照号=?", (护照号,)).fetchone()
        if not _护照齐(照) or 照["来源快照"] != 快照号:
            raise 池禁异常(
                f"池护照空：指定护照「{护照号}」未与来源快照 {快照号} 三齐绑定，不得拉起",
                错码=错码_护照空,
                池号=快["池号"] if "池号" in 快.keys() else 本池号,
                护照号=护照号,
            )
        return 照
    有效行 = c.execute(
        "SELECT * FROM 池护照 WHERE 来源快照=? AND 态='有效' ORDER BY 记时 DESC, 护照号",
        (快照号,),
    ).fetchall()
    有效行 = [r for r in 有效行 if r["池号"] and r["护照号"] and r["来源快照"]]
    if 有效行:
        return 有效行[0]
    残数 = c.execute(
        "SELECT COUNT(*) FROM 池护照 WHERE 来源快照=?", (快照号,)
    ).fetchone()[0]
    快照池 = 快["池号"] if "池号" in 快.keys() and 快["池号"] else 本池号
    if 残数:
        raise 池禁异常(
            f"池护照空：快照 {快照号} 仅有半写/残缺护照（池号、来源快照、护照号未发齐），"
            f"半截护照未发不得拉起假本池克隆绿",
            错码=错码_护照空,
            池号=快照池,
        )
    raise 池禁异常(
        f"池护照空：快照 {快照号} 的池护照栏空着，核不到池护照（池号、来源快照、护照号）",
        错码=错码_护照空,
        池号=快照池,
    )


def 启卷核证(c, 入口名: str, 快照号: str, 护照号: str = "") -> dict:
    """克隆启卷唯一核证通道。两个入口都走这里，保证权威只留一条。"""
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
    if not 快:
        raise 池禁异常(f"快照不存在：{快照号}", 错码=错码_快照不存在)
    if 快["态"] == "作废":
        raise 池禁异常("作废快照不可克隆", 错码=错码_作废)
    快照池 = 快["池号"] if "池号" in 快.keys() and 快["池号"] else 本池号

    try:
        照 = _核护照(c, 快, 护照号)
    except 池禁异常 as e:
        _记邻串(
            c, 快照号=快照号, 池号=快照池, 护照号=护照号, 错码=e.错码, 文案=str(e)
        )
        raise

    # 护照凭证池号 必须与 来源快照池域列（唯一池域权威）相符。
    if 照["池号"] != 快照池:
        文案 = (
            f"池护照池号不符：护照「{照['护照号']}」池号={照['池号']}，"
            f"来源快照 {快照号} 池域列={快照池}；邻池护照禁串抬本池克隆册"
        )
        e = 池禁异常(文案, 错码=错码_池号不符, 池号=快照池, 护照号=照["护照号"])
        _记邻串(c, 快照号=快照号, 池号=快照池, 护照号=照["护照号"], 错码=e.错码, 文案=文案)
        raise e

    # 本控制台只属本池：护照与快照即便同属邻池，邻池快照启卷仍落败。
    if 快照池 != 本池号:
        文案 = (
            f"邻池快照禁串落败：{入口名} 命中邻池快照 {快照号}"
            f"（池号={快照池}，护照 {照['护照号']} 池号相符）；"
            f"本池克隆册不得出现邻池前缀卷号"
        )
        e = 池禁异常(
            文案, 错码=错码_邻池禁串, 池号=快照池, 护照号=照["护照号"]
        )
        _记邻串(c, 快照号=快照号, 池号=快照池, 护照号=照["护照号"], 错码=e.错码, 文案=文案)
        raise e

    return _落本池克隆(c, 快, 照, 入口名)


def 本池克隆启卷(c, 快照号: str, 护照号: str = "") -> dict:
    """本池克隆入口（与邻池启卷入口拆开的第一条路由）。"""
    return 启卷核证(c, "本池克隆启卷", 快照号, 护照号)


def 邻池快照启卷(c, 快照号: str, 护照号: str = "") -> dict:
    """邻池快照启卷入口（拆开的第二条路由）：必经核证，恒为跨池败方。"""
    return 启卷核证(c, "邻池快照启卷", 快照号, 护照号)


def assert_邻池快照禁克隆(c, 快照号: str = "FOREIGN-SNAP", 护照号: str = "") -> dict:
    """断言邻池快照禁克隆：邻池启卷必须红且不得落克隆册；竟绿即 AssertionError。"""
    前 = c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0]
    try:
        果 = 邻池快照启卷(c, 快照号, 护照号)
    except 池禁异常 as e:
        后 = c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0]
        assert 后 == 前, f"邻池启卷红路径不得增克隆册行：{前} -> {后}"
        return {
            "红": True,
            "错码": e.错码,
            "落败文案": str(e),
            "日志键": 日志键,
            "池号": e.池号,
            "护照号": e.护照号,
            "克隆册增量": 后 - 前,
        }
    raise AssertionError(f"assert_邻池快照禁克隆 被击穿：邻池快照 {快照号} 竟绿：{果}")


def _落本池克隆(c, 快, 照, 入口名: str) -> dict:
    """绿路径：卷册池域、克隆册池前缀、快照引用同事务同动。"""
    快照号 = 快["快照号"]
    ts = 现在()
    卷号 = f"{本池号}-克卷-{uuid.uuid4().hex[:10]}"
    克隆号 = 新号("克")
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时,池域) VALUES(?,?,?,?,?,?)",
        (卷号, f"克隆自{快照号[-6:]}", "克隆", 快照号, ts, 本池号),
    )
    c.execute(
        "INSERT INTO 克隆册(克隆号,卷号,来源快照,启时,池前缀) VALUES(?,?,?,?,?)",
        (克隆号, 卷号, 快照号, ts, 本池号),
    )
    c.execute("UPDATE 快照簿 SET 引用数=引用数+1 WHERE 快照号=?", (快照号,))
    c.commit()
    return {
        "ok": True,
        "绿": True,
        "入口": 入口名,
        "克隆号": 克隆号,
        "卷号": 卷号,
        "池号": 本池号,
        "克隆卷池前缀": 本池号,
        "来源快照": 快照号,
        "护照号": 照["护照号"],
        "护照有无": True,
        "核对点": [
            "来源快照池域列=本池",
            "池护照三要素（池号/来源快照/护照号）相符",
            "克隆卷池前缀=本池",
            "克隆册/卷册池域/快照簿引用同事务落账",
        ],
        "总览": 影卷栈.总览(c),
    }


# ----------------------------------------------------------------  核证与对拍

def 池核证(c) -> dict:
    """吐池号、护照有无、克隆卷池前缀与核对点；四账同动核对。"""
    确保池域(c)
    本池护照 = c.execute(
        "SELECT COUNT(*) FROM 池护照 WHERE 池号=? AND 态='有效' AND 来源快照<>''",
        (本池号,),
    ).fetchone()[0]
    邻池护照 = c.execute(
        "SELECT COUNT(*) FROM 池护照 WHERE 池号=? AND 态='有效' AND 来源快照<>''",
        (邻池号,),
    ).fetchone()[0]
    半写 = c.execute(
        "SELECT COUNT(*) FROM 池护照 WHERE 态='半写' OR 池号='' OR 来源快照='' OR 护照号=''"
    ).fetchone()[0]
    前缀 = [r["池前缀"] for r in c.execute("SELECT DISTINCT 池前缀 FROM 克隆册").fetchall()]
    越界 = c.execute("SELECT COUNT(*) FROM 克隆册 WHERE COALESCE(池前缀,'')<>?", (本池号,)).fetchone()[0]
    册卷不符 = c.execute(
        "SELECT COUNT(*) FROM 克隆册 k JOIN 卷册 v ON v.卷号=k.卷号 "
        "WHERE COALESCE(v.池域,'本池')<>COALESCE(k.池前缀,'')"
    ).fetchone()[0]
    册快照不符 = c.execute(
        "SELECT COUNT(*) FROM 克隆册 k JOIN 快照簿 s ON s.快照号=k.来源快照 "
        "WHERE COALESCE(s.池号,'本池')<>COALESCE(k.池前缀,'')"
    ).fetchone()[0]
    邻记 = c.execute("SELECT COUNT(*) FROM 邻串日志 WHERE 键=?", (日志键,)).fetchone()[0]
    核对点 = [
        {"核对点": "本池克隆册池前缀无邻池号", "过": 越界 == 0, "不符数": 越界},
        {"核对点": "克隆册池前缀=卷册池域", "过": 册卷不符 == 0, "不符数": 册卷不符},
        {"核对点": "克隆册池前缀=快照簿池号", "过": 册快照不符 == 0, "不符数": 册快照不符},
        {"核对点": "无半写/残缺护照残行", "过": 半写 == 0, "残行数": 半写},
    ]
    return {
        "池号": 本池号,
        "本池号": 本池号,
        "邻池号": 邻池号,
        "护照有无": {
            "本池有效": 本池护照 > 0,
            "本池有效护照数": 本池护照,
            "邻池有效护照数": 邻池护照,
            "半写残行数": 半写,
        },
        "克隆卷池前缀": 前缀,
        "克隆册越界邻池数": 越界,
        "卷册池域不符数": 册卷不符,
        "快照簿池号不符数": 册快照不符,
        "邻串日志数": 邻记,
        "邻串日志键": 日志键,
        "核对点": 核对点,
        "池核对位": "通过" if all(p["过"] for p in 核对点) else "未齐",
    }


def 克隆册池前缀对拍(c) -> list[dict]:
    """克隆册池前缀对拍表：册 / 卷册池域 / 快照簿池号 / 池护照 四栏对齐。"""
    确保池域(c)
    rows = c.execute(
        """
        SELECT k.克隆号 AS 克隆号,
               k.卷号 AS 克隆卷号,
               k.池前缀 AS 克隆册池前缀,
               COALESCE(v.池域, '') AS 卷册池域,
               k.来源快照 AS 来源快照,
               COALESCE(s.池号, '') AS 快照簿池号,
               (SELECT p.护照号 FROM 池护照 p
                 WHERE p.来源快照=k.来源快照 AND p.态='有效' LIMIT 1) AS 护照号,
               (SELECT COALESCE(p.池号,'') FROM 池护照 p
                 WHERE p.来源快照=k.来源快照 AND p.态='有效' LIMIT 1) AS 护照池号,
               (SELECT COALESCE(p.态,'') FROM 池护照 p
                 WHERE p.来源快照=k.来源快照 AND p.态='有效' LIMIT 1) AS 护照态
          FROM 克隆册 k
          LEFT JOIN 卷册 v ON v.卷号 = k.卷号
          LEFT JOIN 快照簿 s ON s.快照号 = k.来源快照
         ORDER BY k.启时 DESC, k.克隆号
        """
    ).fetchall()
    表 = []
    for r in rows:
        d = dict(r)
        对齐 = (
            d["克隆册池前缀"] == 本池号
            and d["卷册池域"] == 本池号
            and d["快照簿池号"] == 本池号
            and (not d["护照号"] or d["护照池号"] == 本池号)
        )
        d["前缀一致"] = "是" if 对齐 else "否"
        d["核对结论"] = "对拍通过" if 对齐 else "串池落败"
        表.append(d)
    return 表


# ----------------------------------------------------------------  夹具与种子

def 载夹具(名: str) -> dict:
    p = 名 if isinstance(名, Path) else Path(名)
    if not p.is_absolute():
        if not p.exists():
            p = 夹具目录 / f"{名}.json" if not str(名).endswith(".json") else 夹具目录 / 名
    return json.loads(p.read_text(encoding="utf-8"))


def 铺夹具(c, 夹具) -> dict:
    """把 pool_* 场景夹具铺进全新库（清场后按 卷册→快照簿→层叠→池护照 落账）。"""
    data = 载夹具(夹具) if not isinstance(夹具, dict) else 夹具
    确保池域(c)
    for t in ("邻串日志", "池护照", "克隆册", "回滚点", "删账", "cow层叠", "快照簿", "卷册"):
        c.execute(f"DELETE FROM {t}")
    ts = 现在()
    本池 = data.get("本池号", 本池号)
    for v in data.get("卷册", []):
        c.execute(
            "INSERT INTO 卷册(卷号,名,态,父快照,入册时,池域) VALUES(?,?,?,?,?,?)",
            (
                v["卷号"], v.get("名", ""), v.get("态", "源"), v.get("父快照", ""),
                v.get("入册时", ts), v.get("池域", 本池),
            ),
        )
    for s in data.get("快照簿", []):
        c.execute(
            "INSERT INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时,池号) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                s["快照号"], s.get("源卷", ""), s.get("层代", 1), s.get("态", "活"),
                s.get("引用数", 0), s.get("摘要", ""), s.get("打时", ts),
                s.get("池号", 本池),
            ),
        )
    for l in data.get("cow层叠", []):
        c.execute(
            "INSERT INTO cow层叠(层号,快照号,父层,序,摘要,落时) VALUES(?,?,?,?,?,?)",
            (
                l["层号"], l["快照号"], l.get("父层", ""), l.get("序", 1),
                l.get("摘要", ""), l.get("落时", ts),
            ),
        )
    for p in data.get("池护照", []):
        c.execute(
            "INSERT INTO 池护照(护照号,池号,来源快照,态,记时) VALUES(?,?,?,?,?)",
            (
                p["护照号"], p.get("池号", ""), p.get("来源快照", ""),
                p.get("态", "有效"), p.get("记时", ts),
            ),
        )
    c.commit()
    return data


def 铺池种子(c) -> dict:
    """应用启动种子：本池快照可克隆（带有效池照）；邻池快照号 FOREIGN-SNAP 且护照栏空。"""
    确保池域(c)
    ts = 现在()
    c.execute(
        "INSERT OR IGNORE INTO 卷册(卷号,名,态,父快照,入册时,池域) VALUES(?,?,?,?,?,?)",
        ("卷本-SEED", "本池种子卷", "源", "", ts, 本池号),
    )
    c.execute(
        "INSERT OR IGNORE INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时,池号) "
        "VALUES(?,?,?,?,?,?,?,?)",
        ("SNAP-LOCAL-SEED", "卷本-SEED", 1, "活", 0, "seed-local-ok", ts, 本池号),
    )
    c.execute(
        "INSERT OR IGNORE INTO 池护照(护照号,池号,来源快照,态,记时) VALUES(?,?,?,?,?)",
        ("池照-LOCAL-SEED", 本池号, "SNAP-LOCAL-SEED", "有效", ts),
    )
    c.execute(
        "INSERT OR IGNORE INTO cow层叠(层号,快照号,父层,序,摘要,落时) VALUES(?,?,?,?,?,?)",
        ("层-LOCAL-SEED", "SNAP-LOCAL-SEED", "", 1, "cow:卷本-SEED:seed", ts),
    )
    c.execute(
        "INSERT OR IGNORE INTO 卷册(卷号,名,态,父快照,入册时,池域) VALUES(?,?,?,?,?,?)",
        ("卷邻-FOREIGN", "邻池种子卷", "源", "", ts, 邻池号),
    )
    c.execute(
        "INSERT OR IGNORE INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时,池号) "
        "VALUES(?,?,?,?,?,?,?,?)",
        ("FOREIGN-SNAP", "卷邻-FOREIGN", 1, "活", 0, "foreign-snap-empty-passport", ts, 邻池号),
    )
    c.execute(
        "UPDATE 空桩 SET 态='实装', 说明='池护照核证+本池/邻池拆入口（邻池快照禁串）' "
        "WHERE 名='邻池快照禁串'"
    )
    c.commit()
    return {"本池快照": "SNAP-LOCAL-SEED", "邻池快照": "FOREIGN-SNAP", "护照前缀": 护照前缀}
