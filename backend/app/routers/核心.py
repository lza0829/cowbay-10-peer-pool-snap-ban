from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.db import 连接
from app.modules import 影卷栈
from app.modules import 邻池快照禁串 as 邻池禁串

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "影卷"}


@api.get("/总览")
def 总览():
    c = 连接()
    try:
        return 影卷栈.总览(c)
    finally:
        c.close()


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/卷册")
def 列卷():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 卷册 ORDER BY 入册时, 卷号").fetchall()]
    c.close()
    return rows


@api.get("/快照簿")
def 列快照():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 快照簿 ORDER BY 打时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/cow层叠")
def 列层():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM cow层叠 ORDER BY 序").fetchall()]
    c.close()
    return rows


@api.get("/克隆册")
def 列克隆():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 克隆册 ORDER BY 启时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/回滚点")
def 列回滚():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 回滚点 ORDER BY 落时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/删账")
def 列删账():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 删账 ORDER BY 记时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/影卷核")
def 核():
    c = 连接()
    try:
        核 = 影卷栈.影卷核(c)
        核["池核证"] = 邻池禁串.池核证(c)
        return 核
    finally:
        c.close()


@api.post("/演示清台")
def 清台():
    c = 连接()
    try:
        果 = 影卷栈.演示清台(c)
        邻池禁串.确保池域(c)
        c.execute("DELETE FROM 池护照")
        c.execute("DELETE FROM 邻串日志")
        c.commit()
        果["池种子"] = 邻池禁串.铺池种子(c)
        return 果
    finally:
        c.close()


class 快照体(BaseModel):
    卷号: str = "卷甲"


@api.post("/演示快照")
def 打快照(body: 快照体):
    c = 连接()
    try:
        果 = 影卷栈.演示快照(c, body.卷号)
        # 本池快照落账即签池护照（池域权威仍在快照簿.池号 列）
        果["池照号"] = 邻池禁串.随快照签护照(c, 果["快照号"])
        return 果
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 克隆体(BaseModel):
    快照号: str


@api.post("/自快照克隆")
def 克隆(body: 克隆体):
    """主链旧入口：收敛到本池克隆核证闸（本池快照 + 有效池护照才绿）。"""
    c = 连接()
    try:
        return 邻池禁串.本池克隆启卷(c, body.快照号)
    except 邻池禁串.池禁异常 as e:
        raise HTTPException(400, str(e)) from e
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 池克隆体(BaseModel):
    快照号: str
    护照号: str = ""


@api.post("/本池克隆启卷")
def 本池克隆启卷路由(body: 池克隆体):
    """本池克隆入口（与邻池启卷拆开）：池域=本池且池护照三齐相符才绿。"""
    c = 连接()
    try:
        邻池禁串.确保池域(c)
        return 邻池禁串.本池克隆启卷(c, body.快照号, body.护照号)
    except 邻池禁串.池禁异常 as e:
        return JSONResponse(status_code=400, content=邻池禁串.红票内容(e))
    finally:
        c.close()


@api.post("/邻池快照启卷")
def 邻池快照启卷路由(body: 池克隆体):
    """邻池快照启卷入口（拆开）：必须核护照且池号相符；跨池一律红并记 foreign-pool-clone。"""
    c = 连接()
    try:
        邻池禁串.确保池域(c)
        return 邻池禁串.邻池快照启卷(c, body.快照号, body.护照号)
    except 邻池禁串.池禁异常 as e:
        return JSONResponse(status_code=400, content=邻池禁串.红票内容(e))
    finally:
        c.close()


@api.get("/池护照")
def 池护照列表(池号: str = ""):
    """池护照样张，?池号=本池|邻池 按池号过滤。"""
    c = 连接()
    try:
        return 邻池禁串.护照样张(c, 池号)
    finally:
        c.close()


@api.get("/邻串日志")
def 邻串日志列表(键: str = ""):
    c = 连接()
    try:
        return 邻池禁串.邻串日志列表(c, 键 or 邻池禁串.日志键)
    finally:
        c.close()


@api.get("/池核证")
def 池核证路由():
    c = 连接()
    try:
        return 邻池禁串.池核证(c)
    finally:
        c.close()


@api.get("/克隆册池前缀对拍")
def 克隆册池前缀对拍路由():
    c = 连接()
    try:
        return 邻池禁串.克隆册池前缀对拍(c)
    finally:
        c.close()


@api.post("/池护照清残")
def 池护照清残路由():
    c = 连接()
    try:
        return 邻池禁串.清残半写护照(c)
    finally:
        c.close()


class 删体(BaseModel):
    快照号: str


@api.post("/强删快照")
def 强删(body: 删体):
    c = 连接()
    try:
        return 影卷栈.强删快照(c, body.快照号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 回滚体(BaseModel):
    卷号: str
    目标快照: str


@api.post("/封印回滚点")
def 封印(body: 回滚体):
    c = 连接()
    try:
        return 影卷栈.封印回滚点(c, body.卷号, body.目标快照)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()
