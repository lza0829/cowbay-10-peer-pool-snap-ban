# 影卷（cowbay）

系统与底层 · 虚拟化/容器 · 卷快照 COW 控制台

- 前端 http://127.0.0.1:7600
- 接口 http://127.0.0.1:12600

```bash
docker compose up -d --build
```

## 邻池快照禁串 · 跨池克隆启卷收口

池护照采用**单权威通道**：来源快照池域只认 `快照簿.池号` 列；`池护照` 表是唯一护照凭证
（护照号前缀 `池照`，三要素：池号 / 来源快照 / 护照号，须 `态=有效` 且齐全）；
`克隆册.池前缀`、`卷册.池域` 仅为启卷落账结果，不参与来源归属判定，册与列不双写权威。
两个入口拆开：`POST /本池克隆启卷`（本池+有效池照→绿，卷号前缀 `本池-克卷-`）与
`POST /邻池快照启卷`（必经同一核证闸；无护照/半写→错码 `池护照空`，护照池号与快照池域不符→
`池护照池号不符`，护照与快照同属邻池→`邻池快照禁串` 落败并写日志键 `foreign-pool-clone`）。

```bash
cd backend
python -m pytest tests/test_本池克隆绿.py tests/test_邻池启卷红.py -v   # 交付测试（全量 13 测）
python ../scripts/本邻池克隆对撞.py            # 对撞核证：先邻红再本绿 + 8线程对撞 + 出表
python ../scripts/本邻池克隆对撞.py --池号 本池 # 护照样张按池号过滤
```

- 夹具：`fixtures/pool_clone_ok.json`、`fixtures/pool_clone_foreign.json`（邻池哨兵快照号 `FOREIGN-SNAP`），
  另备 `pool_passport_half.json`（护照半写）、`pool_foreign_start.json`（邻池启卷/抽护照）、
  `pool_clone_foreign_interleave.json`（本池克隆×邻池启卷交错对撞）、
  `pool_foreign_passport_cross.json`（邻池护照串本池）。
- 单独交付表：`交付/克隆册池前缀对拍表.csv`（克隆册池前缀 × 卷册池域 × 快照簿池号 × 池护照）、
  `交付/池护照样张.csv`（按池号过滤）。
- 护照不可手改：无改护照路由，库层 `池护照_禁手改` 触发器对 UPDATE 直接 ABORT；
  `POST /池护照清残` 仅清退半写/残缺行。
- 核证接口：`GET /池核证`（池号、护照有无、克隆卷池前缀、核对点）、`GET /池护照?池号=`、
  `GET /克隆册池前缀对拍`、`GET /邻串日志?键=foreign-pool-clone`。

