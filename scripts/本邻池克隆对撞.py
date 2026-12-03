#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本邻池克隆对撞：跨池克隆启卷收口核证脚本（交付物之一）。

职责：
1. 联调收口：先邻池快照启卷红（assert_邻池快照禁克隆），再本池克隆绿；
2. 逐夹具核证：pool_clone_ok / pool_clone_foreign / pool_passport_half /
   pool_foreign_start / pool_clone_foreign_interleave / pool_foreign_passport_cross；
3. 多线程交错对撞：本池克隆与邻池启卷并发，败方（邻池）不得绿；
4. 吐核证四要素（池号、护照有无、克隆卷池前缀、核对点）与 foreign-pool-clone 日志键；
5. 单独交付：交付/克隆册池前缀对拍表.csv、交付/池护照样张.csv（样张可 --池号 过滤）。

用法：
    python3 scripts/本邻池克隆对撞.py [--池号 本池|邻池]
退出码 0 = 全部断言通过；非 0 = 有击穿。
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import tempfile
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

# 独立临时库：脚本不碰 backend/data 与任何既有库。
_TMP = Path(tempfile.mkdtemp(prefix="cowbay-duizhuang-"))
os.environ["数据目录"] = str(_TMP)

import app.db as dbmod  # noqa: E402

dbmod.数据目录 = _TMP
dbmod.库路径 = _TMP / "影卷.db"

from app.db import 连接  # noqa: E402
from app.modules import 邻池快照禁串 as L  # noqa: E402

交付目录 = ROOT / "交付"

失败: list[str] = []
通过数 = 0


def check(cond: bool, 文案: str) -> None:
    global 通过数
    if cond:
        通过数 += 1
        print(f"  [PASS] {文案}")
    else:
        失败.append(文案)
        print(f"  [FAIL] {文案}")


def 新库连接():
    return 连接()


def 载(夹具名):
    c = 新库连接()
    try:
        return L.铺夹具(c, 夹具名)
    finally:
        c.close()


def 印核证(c, 标题: str) -> dict:
    核 = L.池核证(c)
    print(f"\n===== 池核证 · {标题} =====")
    print(f"池号: {核['池号']}（邻池号 {核['邻池号']}）")
    print(f"护照有无: {核['护照有无']}")
    print(f"克隆卷池前缀: {核['克隆卷池前缀']}")
    print(f"邻串日志键: {核['邻串日志键']}（{核['邻串日志数']} 条）")
    for p in 核["核对点"]:
        print(f"  [{'PASS' if p['过'] else 'FAIL'}] {p['核对点']} {p}")
    print(f"池核对位: {核['池核对位']}")
    return 核


def 阶段_收口先后():
    print("\n########## 阶段1 联调收口：先邻池启卷红，再本池克隆绿 ##########")
    载("pool_clone_foreign_interleave")
    c = 新库连接()
    try:
        # 先：邻池红（FOREIGN-SNAP 无护照 → 池护照空）
        红 = L.assert_邻池快照禁克隆(c, "FOREIGN-SNAP")
        print(f"  [收口·先] 邻池启卷红: 错码={红['错码']} | {红['落败文案'][:70]}")
        check(红["红"] and 红["错码"] == "池护照空", "收口先步：邻池 FOREIGN-SNAP 启卷红且错码池护照空")
        check(红["日志键"] == "foreign-pool-clone", "收口先步：邻串日志键 foreign-pool-clone")

        # 后：本池绿
        绿 = L.本池克隆启卷(c, "SNAP-LOCAL-IL")
        print(f"  [收口·后] 本池克隆绿: 卷号={绿['卷号']} 护照={绿['护照号']}")
        check(绿["绿"] and 绿["池号"] == "本池", "收口后步：本池 SNAP-LOCAL-IL 克隆绿")
        check(绿["卷号"].startswith("本池-克卷-"), "收口后步：克隆卷带本池池前缀")
        check(绿["护照号"].startswith("池照"), "收口后步：护照前缀为「池照」")
    finally:
        c.close()


def 阶段_ok夹具():
    print("\n########## 阶段2 pool_clone_ok：本池克隆绿 + 对拍 ##########")
    载("pool_clone_ok")
    c = 新库连接()
    try:
        绿 = L.本池克隆启卷(c, "SNAP-LOCAL-OK")
        check(绿["绿"] and 绿["护照号"] == "池照-LOCALOK01", "ok夹具：本池克隆绿且核到指定池护照")
        check(all(p["过"] for p in L.池核证(c)["核对点"]), "ok夹具：池核证全部核对点通过")
        表 = L.克隆册池前缀对拍(c)
        check(len(表) == 1 and 表[0]["核对结论"] == "对拍通过", "ok夹具：克隆册池前缀对拍通过")
        # 同库邻池快照仍红
        红 = L.assert_邻池快照禁克隆(c, "FOREIGN-SNAP")
        check(红["错码"] == "池护照空", "ok夹具对照：邻池 FOREIGN-SNAP 无护照红")
    finally:
        c.close()


def 阶段_foreign主夹具():
    print("\n########## 阶段3 pool_clone_foreign：assert_邻池快照禁克隆 ##########")
    载("pool_clone_foreign")
    c = 新库连接()
    try:
        红 = L.assert_邻池快照禁克隆(c, "FOREIGN-SNAP")
        check(红["红"] and 红["错码"] == "池护照空", "foreign夹具：assert_邻池快照禁克隆 返回红/池护照空")
        日志 = L.邻串日志列表(c, L.日志键)
        check(len(日志) >= 1 and all(x["键"] == "foreign-pool-clone" for x in 日志),
              "foreign夹具：邻串日志键全部为 foreign-pool-clone")
        check(c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0] == 0,
              "foreign夹具：红路径后本池克隆册仍为空")
    finally:
        c.close()


def 阶段_half清残():
    print("\n########## 阶段4 pool_passport_half：半写禁假绿 → 清残 → 单独绿 ##########")
    载("pool_passport_half")
    c = 新库连接()
    try:
        try:
            L.本池克隆启卷(c, "SNAP-LOCAL-HALF")
            check(False, "半写护照唯一凭证时本池克隆竟绿（击穿）")
        except L.池禁异常 as e:
            check(e.错码 == "池护照空" and "半写" in str(e),
                  f"半写护照拉起被拒（错码={e.错码}，文案含半写）")
        check(c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0] == 0, "半写红路径不落克隆册")

        清 = L.清残半写护照(c)
        print(f"  清残结果: {清}")
        check(清["清退数"] >= 1 and "池照-HALF0001" in 清["清退护照"], "清残：半写护照 池照-HALF0001 被清退")
        check(清["残留有效护照"] == 1, "清残：有效本池护照保留")

        绿 = L.本池克隆启卷(c, "SNAP-LOCAL-OK")
        check(绿["绿"] and 绿["护照号"] == "池照-LOCALOK02", "清残后：完好本池快照克隆单独绿")
        check(L.池核证(c)["池核对位"] == "通过", "清残后：池核证通过（无残行、前缀齐）")
    finally:
        c.close()


def 阶段_foreign_start抽护照():
    print("\n########## 阶段5 pool_foreign_start：护照相符仍禁 → 抽护照 → 红 ##########")
    载("pool_foreign_start")
    c = 新库连接()
    try:
        try:
            L.邻池快照启卷(c, "FOREIGN-SNAP")
            check(False, "持邻池有效护照时邻池启卷竟绿（击穿）")
        except L.池禁异常 as e:
            文案 = str(e)
            print(f"  邻串落败文案: {文案}")
            check(e.错码 == "邻池快照禁串", f"邻池护照池号相符但跨池：错码={e.错码}")
            check(all(w in 文案 for w in ("邻池快照禁串落败", "FOREIGN-SNAP", "邻池")),
                  "邻串落败文案含『邻池快照禁串落败 / FOREIGN-SNAP / 邻池』可断言")
        check(L.抽掉护照(c, "FOREIGN-SNAP") == 1, "抽护照：移除 FOREIGN-SNAP 的邻池护照")
        try:
            L.邻池快照启卷(c, "FOREIGN-SNAP")
            check(False, "抽护照后邻池启卷竟绿（击穿）")
        except L.池禁异常 as e:
            check(e.错码 == "池护照空", f"抽护照后再邻池启卷须红且错码池护照空（实际={e.错码}）")
        check(c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0] == 0, "阶段5：克隆册始终无邻池行")
    finally:
        c.close()


def 阶段_cross串本池():
    print("\n########## 阶段6 pool_foreign_passport_cross：邻池护照串本池 ##########")
    载("pool_foreign_passport_cross")
    c = 新库连接()
    try:
        try:
            L.本池克隆启卷(c, "SNAP-LOCAL-CROSS")
            check(False, "串池护照（护照池号邻池/快照池域本池）竟绿（击穿）")
        except L.池禁异常 as e:
            check(e.错码 == "池护照池号不符", f"串池护照被判池护照池号不符（实际={e.错码}）")
        try:
            L.本池克隆启卷(c, "SNAP-LOCAL-OKC", "池照-FOREIGN-CROSS")
            check(False, "显式邻池护照号打本池快照竟绿（击穿）")
        except L.池禁异常 as e:
            check(e.错码 == "池护照空", f"显式邻池护照未绑定本池快照被拒（实际={e.错码}）")
        check(c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0] == 0, "串证攻击后克隆册仍空")

        绿 = L.本池克隆启卷(c, "SNAP-LOCAL-OKC")
        check(绿["绿"] and 绿["护照号"] == "池照-LOCALOKC", "未被串扰的真本池护照克隆绿")
        册 = c.execute("SELECT 卷号,池前缀 FROM 克隆册").fetchall()
        check(len(册) == 1 and 册[0]["池前缀"] == "本池" and "邻池" not in 册[0]["卷号"],
              "本池克隆册仅一条本池前缀卷，无邻池号")
    finally:
        c.close()


def 阶段_多线程对撞(线程数: int = 8, 每轮: int = 3):
    print(f"\n########## 阶段7 多线程交错对撞：{线程数} 线程 × {每轮} 轮 ##########")
    载("pool_clone_foreign_interleave")  # 重置为干净交错世界
    屏障 = threading.Barrier(线程数)
    统计 = {"邻红": 0, "邻绿": 0, "本绿": 0, "本红": 0}
    异常: list[str] = []
    锁 = threading.Lock()

    def 工人(号: int):
        c = 新库连接()
        try:
            屏障.wait()
            for 轮 in range(每轮):
                # 交错：每轮先打邻池（败方），再打本池（胜方）
                try:
                    L.邻池快照启卷(c, "FOREIGN-SNAP")
                    with 锁:
                        统计["邻绿"] += 1
                except L.池禁异常:
                    with 锁:
                        统计["邻红"] += 1
                except Exception as e:  # noqa: BLE001
                    with 锁:
                        异常.append(f"线程{号}邻池: {type(e).__name__}: {e}")
                try:
                    果 = L.本池克隆启卷(c, "SNAP-LOCAL-IL")
                    if 果.get("绿"):
                        with 锁:
                            统计["本绿"] += 1
                except L.池禁异常:
                    with 锁:
                        统计["本红"] += 1
                except Exception as e:  # noqa: BLE001
                    with 锁:
                        异常.append(f"线程{号}本池: {type(e).__name__}: {e}\n{traceback.format_exc()}")
        finally:
            c.close()

    线程s = [threading.Thread(target=工人, args=(i,), name=f"对撞-{i}") for i in range(线程数)]
    for t in 线程s:
        t.start()
    for t in 线程s:
        t.join(timeout=120)
    存活 = [t.name for t in 线程s if t.is_alive()]

    print(f"  统计: {统计}；异常 {len(异常)} 条；超时存活 {存活}")
    check(not 存活, "对撞线程全部收口（无卡死）")
    check(not 异常, f"对撞无 SQLite/意外异常（{len(异常)}）")
    期望邻 = 线程数 * 每轮
    check(统计["邻红"] == 期望邻 and 统计["邻绿"] == 0,
          f"对撞败方邻池 {期望邻} 次全红、0 绿（实际红={统计['邻红']} 绿={统计['邻绿']}）")
    check(统计["本绿"] == 期望邻 and 统计["本红"] == 0,
          f"对撞胜方本池 {期望邻} 次全绿（实际绿={统计['本绿']} 红={统计['本红']}）")

    c = 新库连接()
    try:
        # 对撞后再来一次断言助手，败方依旧红
        红 = L.assert_邻池快照禁克隆(c, "FOREIGN-SNAP")
        check(红["红"], "对撞收口后 assert_邻池快照禁克隆 仍红")
        核 = 印核证(c, "多线程对撞后")
        check(核["池核对位"] == "通过", "对撞后池核证通过")
        check(核["克隆册越界邻池数"] == 0 and 核["克隆卷池前缀"] == ["本池"],
              "对撞后本池克隆册池前缀仅本池、无邻池号")
        表 = L.克隆册池前缀对拍(c)
        check(len(表) == 期望邻 and all(r["核对结论"] == "对拍通过" for r in 表),
              f"对拍表 {len(表)} 行（=对撞本池克隆 {期望邻}；邻池红路径不落册）全部对拍通过")
        return c, 核, 表
    except Exception:
        c.close()
        raise


def 写交付表(c, 池号过滤: str = "") -> None:
    交付目录.mkdir(parents=True, exist_ok=True)
    表 = L.克隆册池前缀对拍(c)
    列 = ["克隆号", "克隆卷号", "克隆册池前缀", "卷册池域", "来源快照", "快照簿池号",
          "护照号", "护照池号", "护照态", "前缀一致", "核对结论"]
    p1 = 交付目录 / "克隆册池前缀对拍表.csv"
    with p1.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=列)
        w.writeheader()
        for r in 表:
            w.writerow({k: r.get(k, "") for k in 列})
    print(f"\n[交付] 克隆册池前缀对拍表(单独交付): {p1}（{len(表)} 行）")

    样张 = L.护照样张(c)
    p2 = 交付目录 / "池护照样张.csv"
    with p2.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["护照号", "池号", "来源快照", "态", "记时"])
        w.writeheader()
        for r in 样张:
            w.writerow({k: r.get(k, "") for k in ["护照号", "池号", "来源快照", "态", "记时"]})
    print(f"[交付] 池护照样张(按池号可过滤): {p2}（{len(样张)} 行）")

    if 池号过滤:
        过滤行 = [r for r in 样张 if r["池号"] == 池号过滤]
        p3 = 交付目录 / f"池护照样张_{池号过滤}.csv"
        with p3.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["护照号", "池号", "来源快照", "态", "记时"])
            w.writeheader()
            for r in 过滤行:
                w.writerow({k: r.get(k, "") for k in ["护照号", "池号", "来源快照", "态", "记时"]})
        print(f"[交付] 护照样张按池号过滤 池号={池号过滤}: {p3}（{len(过滤行)} 行）")
        print(f"[样张过滤] 池号={池号过滤}: {[r['护照号'] for r in 过滤行]}")
    else:
        for 池 in (L.本池号, L.邻池号):
            行 = [r for r in 样张 if r["池号"] == 池]
            print(f"[样张过滤] 池号={池}: {[r['护照号'] for r in 行]}")


def main() -> int:
    ap = argparse.ArgumentParser(description="本邻池克隆对撞核证")
    ap.add_argument("--池号", default="", help="护照样张只打印/另出该池过滤表（本池|邻池）")
    args = ap.parse_args()

    print(f"仓库根: {ROOT}")
    print(f"临时库: {_TMP / '影卷.db'}")
    print(f"日志键: {L.日志键}；护照前缀: {L.护照前缀}；本池号: {L.本池号}；邻池号: {L.邻池号}")

    收口c = None
    try:
        阶段_收口先后()
        阶段_ok夹具()
        阶段_foreign主夹具()
        阶段_half清残()
        阶段_foreign_start抽护照()
        阶段_cross串本池()
        收口c, 核, 表 = 阶段_多线程对撞()
        印核证(收口c, "最终交付核对")
        写交付表(收口c, args.池号)
    except Exception:  # noqa: BLE001
        失败.append("阶段执行抛出未捕获异常:\n" + traceback.format_exc())
        print(traceback.format_exc())
    finally:
        if 收口c is not None:
            收口c.close()

    print("\n" + "=" * 60)
    if 失败:
        print(f"对撞结果: 存在 {len(失败)} 项失败：")
        for m in 失败:
            print(f"  - {m}")
        print("对撞结果: 未全部通过")
        return 1
    print(f"对撞结果: 全部通过（断言点 {通过数} 个；先邻池启卷红、再本池克隆绿收口成立；"
          f"对撞败方邻池 0 绿；本池克隆册无邻池前缀）")
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
