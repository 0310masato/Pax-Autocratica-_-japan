# Pax Autocratica 日本語ローカライズ共同作業

Pax Autocratica（Steam AppID `1067360` / BuildID `24690937`）の英語→日本語
ローカライズを、複数PCのCodexで安全に分担するための公開作業リポジトリです。

## 最重要ルール

- 翻訳の意味的な正本は `english` 列だけです。
- 中国語は翻訳元・比較元・推測材料に使いません。
- 同一英文は1つの `unit_id` に統合し、複数PCへ重複配分しません。
- 公開GitHub版には全体の抽出本文を置かず、今回の割当packetだけを共有します。
- 他PCは自分のworkpack末尾3列だけを変更します。
- validatorのPASSと、日本語品質レビューのPASSを分けます。
- ゲーム本体、Unity asset、パッチャー、バックアップはこのリポジトリへ置きません。
- このリポジトリの変更だけでは、ゲームへの再適用を許可しません。

最初に [HANDOFF-OTHER-PC-CODEX.md](HANDOFF-OTHER-PC-CODEX.md) を最後まで読んでください。

## 現在の台帳

- ゲームkey: 46,712
- English-only sourceとして使用できるkey: 45,855
- 英語が空または空白だけで翻訳停止: 852
- slot 0が英語でないため翻訳停止: 5
- exact Englishの翻訳単位: 27,891
- 初回割当: RTX5080 250単位 / Other PC 250単位

全台帳はメインPCの非公開workspaceで保全しています。GitHubでは、翻訳者は割り当てられた
`work/WORKPACK-*.csv` だけを使い、返却用コピーの末尾3列だけを編集してください。

## 他PCの最短手順

```powershell
git clone https://github.com/0310masato/Pax-Autocratica-_-japan.git
cd Pax-Autocratica-_-japan
git fetch origin
git switch -c work/otherpc-20260814-a001 origin/codex/english-localization-workstream

python .\tools\validate_packet.py `
  --snapshot .\SOURCE-SNAPSHOT.json `
  --manifest .\WORKSTREAM-MANIFEST.json `
  --assignments .\work\ASSIGNMENTS-OTHER-PC.csv `
  --workpack .\work\WORKPACK-OTHER-PC.csv `
  --assignment-id otherpc-20260814-a001 `
  --owner other-pc

Copy-Item .\work\WORKPACK-OTHER-PC.csv `
  .\returns\translations-otherpc-20260814-a001.csv
```

返却CSVの末尾3列だけを編集し、`validate_return.py`を通してからbranchをpushし、Draft PRを
作成します。詳細はhandoffと [CONTRIBUTING.md](CONTRIBUTING.md) に従ってください。
初期セットアップPRがmergeされた後の新規batchは、最新の `main` からbranchを作ります。

## ディレクトリ

```text
.
├─ HANDOFF-OTHER-PC-CODEX.md
├─ SOURCE-SNAPSHOT.json
├─ WORKSTREAM-MANIFEST.json
├─ GLOSSARY-EN-JA.csv
├─ work/
│  ├─ ASSIGNMENTS-RTX5080.csv
│  ├─ ASSIGNMENTS-OTHER-PC.csv
│  ├─ WORKPACK-RTX5080.csv
│  └─ WORKPACK-OTHER-PC.csv
├─ returns/
└─ tools/
```

## 境界

ゲームへの統合・Unity bundle生成・適用は、このリポジトリでは行いません。翻訳の返却、
mechanical validation、人間レビューが済んだ後、メインPCで別の明示承認を得て行います。
