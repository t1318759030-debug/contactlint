# ContactLint 通讯录体检

纯本地、零依赖的通讯录体检小工具：给它一份 CSV/TSV/vCard 通讯录，它挑出同号异名、同名多号、完全重复、坏号码、坏邮箱、空联系人、默认名（新建联系人）、联系不上的人，并给出健康分和可人工拍板的合并清单。**默认只读、不联网、不上传、不合并、不删除**；报告里的号码默认打码（138****0001），可放心转发。清洗副本必须显式加 `--cleaned`，且拒绝覆盖原文件。

A local-first, zero-dependency contacts auditor for CSV/TSV/vCard: same number under different names, same name with many numbers, exact duplicates, invalid phones/emails, empty and unreachable contacts — with a health score and a reviewable merge plan. Read-only by default; numbers are masked in reports; it never auto-merges, because "same number, different name" is a human call.

## 为什么不用手机通讯录清理 App / vCard 合并工具

- 手机端清理 App（Contact Cleaner 等）要在手机上装、常带订阅，且直接在真通讯录上合并，合并错了难回滚；销售/行政手里的客户表往往是电脑上的 CSV，根本进不了手机通讯录。
- vcf-merger 等合并工具解决「怎么合并」，不回答「这份通讯录到底乱在哪、哪几组要人来拍板」，且英文、无中文表头与中国号码规则（+86/座机/400）。
- ContactLint 只做一件事：一条命令出中文体检报告，先看清再动手；能机械修的（号码规范化、去完全重复）给清洗副本，要人工拍板的（同号异名是同人还是号码转手）出合并清单，绝不替你决定。

## 安装与使用

需要 Python ≥ 3.10，无第三方依赖。

```bash
git clone https://github.com/t1318759030-debug/contactlint
cd contactlint
python -m contactlint 通讯录.csv
python -m contactlint 通讯录.vcf --format md -o 体检报告.md
python -m contactlint 客户表.csv --require-org        # 缺公司也提示（销售/CRM 用）
python -m contactlint 通讯录.csv --plan 合并清单.csv   # 只出清单，人工填决定
python -m contactlint 通讯录.csv --cleaned 清洗副本.csv # 号码规范化、去完全重复，原文件不动
python -m contactlint 通讯录.csv --show-full           # 报告显示完整号码（默认打码）
```

表头自动识别中英文（姓名/手机/邮箱/公司/职位，name/phone/email/company/title），无表头按「姓名,电话,邮箱,公司,职位」顺序读；GBK 编码的 CSV 也能读。`+86 138-0000-0001` 与 `13800000001` 视为同一号码。

试一下自带示例（虚构数据）：

```bash
python -m contactlint examples/demo.csv    # 同号异名/坏号码/默认名，健康分 78
python -m contactlint examples/clean.csv   # 整齐通讯录，健康分 100
python -m contactlint examples/demo.vcf    # vCard 同样能查
```

## 检查项

| 级别 | 内容 |
|---|---|
| 错误 | 空联系人、电话格式异常（非 11 位手机号/座机/400·800）、邮箱格式异常 |
| 警告 | 同号异名、同邮箱异名、同人同号重复、完全重复行、无姓名、默认名、纯数字姓名、既无电话也无邮箱 |
| 提示 | 同名多号、座机、缺公司（`--require-org` 时） |

安全规则：默认只读；`--plan` 只出清单不执行；`--cleaned` 只写新文件、拒绝覆盖原文件，且同号异名两行都保留——谁对谁错由你拍板。

## 退出码

`0` 没发现警告/错误 · `1` 发现警告/错误 · `2` 文件不存在或拒绝覆盖原文件。可作导入 CRM 前的闸门。

## 付费与定制

核心工具开源免费（MIT）。行业客户表规范包（销售/财务/工程通讯录专用检查项）与定制规则为付费服务，联系：1318759030@qq.com

## License

MIT
