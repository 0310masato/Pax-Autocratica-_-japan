# Pax Autocratica 英語→日本語ローカライズ：他PC Codex Handoff

契約版: `PA-LOC-2PC-v2`

## 0. 最初に守ること

この文書を最初に最後まで読むこと。今回の作業は、配布された250個の英語翻訳単位を日本語へ
訳し、検証済みCSVを返すところまでである。

- 意味の正本は `english` 列だけ。
- 中国語は読まない、参照しない、推測材料にしない。
- ゲーム本体、Unity asset、パッチャー、バックアップを変更しない。
- GitHubでは自分のassignment branchへのcommit / pushとDraft PRだけを行う。
- `main`への直接push、merge、他assignment branchの変更はしない。
- 担当外の翻訳単位を追加しない。
- 不明な英文は推測せず `needs_context` にする。

## 1. 固定ソース

翻訳台帳は次の原本スナップショットから抽出された。

- Steam AppID: `1067360`
- Steam BuildID: `24690937`
- 原本 `data.unity3d`
  - bytes: `506356251`
  - SHA-256: `c1a121365d176935129f2b81996128de0f1afd4f5cde387b161ba43118ad6ea2`
- 原本font bundle
  - bytes: `53023641`
  - SHA-256: `4c4e8bbd9502749600b4bc504503cab7dd15cf87bf46ca137e12ddbc8fba190c`
- 旧参考訳CSV SHA-256:
  `2fa1823cee0eb1ca3c9e82e0884f0341c1fecf721f51060bcf6418191897f559`

メインPCでは原本を、ゲームルート外へ公開しないバックアップ領域に保全している。
公開リポジトリには、そのローカル絶対パスを記録しない。

メインPCのゲーム本体には技術確認用パッチが適用済みだが、現在の翻訳作業では凍結する。
他PCはゲームやバックアップを必要としない。正本GitHubのcloneだけで作業する。

`SOURCE-SNAPSHOT.json` の `source_snapshot_sha256` が、このpacketのmanifestと一致しなければ
STOPする。

## 2. English-onlyポリシー

### 2.1 使用してよい情報

- `english`: 唯一の意味的な翻訳元。
- `key_sample`: 文脈を判断する識別子。
- `category_hint`: UI、HUD、Story等の補助文脈。
- `GLOSSARY-EN-JA.csv`: `status=provisional` の初期表記案。英文の意味を上書きしない。

### 2.2 使用禁止

- `chinese` 列。
- 中国語のゲーム画面、資料、機械翻訳、既存中国語訳。
- メインPCの `source-audit` や旧 `translations.csv`。
- 既存日本語seedを、英文を読まずにコピーすること。

packet内のCSV headerに `chinese` がある、または中国語資料が混入している場合は、その内容を
使わずSTOPし、ファイル名とSHA-256をメインPCへ報告する。

## 3. GitHub作業ツリーの正規内容

正本リポジトリ:

`https://github.com/0310masato/Pax-Autocratica-_-japan`

初回Other PC作業は、セットアップ中の
`origin/codex/english-localization-workstream` から
`work/otherpc-20260814-a001` branchを作る。セットアップPRがmergeされた後の新規batchは、
最新の `main` からbranchを作る。正規配置は次のとおり。

```text
HANDOFF-OTHER-PC-CODEX.md
SOURCE-SNAPSHOT.json
WORKSTREAM-MANIFEST.json
GLOSSARY-EN-JA.csv
work/ASSIGNMENTS-OTHER-PC.csv
work/WORKPACK-OTHER-PC.csv
returns/
tools/validate_packet.py
tools/validate_return.py
```

ZIP fallbackを別途受け取った場合だけ、`CHECKSUMS.txt` を照合する。GitHub cloneではcommit SHAと
GitHub上のfile historyを正本とし、workpack/manifest内のSHA-256をvalidatorで照合する。

assignment IDは `otherpc-20260814-a001`、ownerは `other-pc`。

`work/WORKPACK-OTHER-PC.csv` は、同一英文を1つにまとめた250翻訳単位である。同じ英文は別PCへ
割り当てていない。1翻訳単位の日本語は、後で `unit_id` を使って複数のゲームkeyへ展開される。

## 4. 編集してよい列

workpackの列順は固定。

```text
assignment_id
unit_id
owner
priority
category_hint
key_count
key_sample
english
english_sha256
placeholder_signature
tag_signature
url_signature
newline_signature
whitespace_signature
japanese_translation
translation_status
translator_notes
```

変更してよいのは末尾3列だけ。

- `japanese_translation`
- `translation_status`
- `translator_notes`

それ以外の14列、行数、行順、CSV headerを変更しない。

## 5. translation_status

返却時は全250行を次のいずれかにする。

- `translated`
  - `japanese_translation` 必須。
  - 英文の情報を足さず、簡潔で自然なゲームUI日本語にする。
- `needs_context`
  - 英語とmetadataだけでは意味を安全に決められない場合。
  - `japanese_translation` は空。
  - `translator_notes` に不足文脈を記載する。
- `intentional_unchanged`
  - URL、識別子、固有表記など、日本語も英語と完全一致させる場合。
  - `japanese_translation` は `english` と完全一致。
  - `translator_notes` に理由を書く。

初期値 `untranslated` は返却時に残さない。

翻訳品質の `accepted` / `approved` / `reviewed` はメインPCだけが後で判定するため、他PCは
記録しない。機械検証PASSと訳文レビューPASSは別gateである。

## 6. 翻訳規則

### 6.1 placeholder

`{0}`、`{1:N0}`、`${name}`、`%s` 等は、綴り・個数・順序を完全に保持する。全角化、翻訳、
削除、追加、番号変更をしない。

### 6.2 rich-text tag

`<b>`、`</b>`、`<color=...>`、`</color>` 等は、tag名・属性・開閉順・nestingを完全に
保持する。sourceにないtagを追加しない。

### 6.3 URL、改行、空白

- URLは完全一致で保持する。
- 実LF/CRLFと文字列 `\n` を区別し、種類・個数・順序を保持する。
- 先頭・末尾空白とtab数を保持する。
- 構造を保った自然な訳が作れない場合は `needs_context` にする。

### 6.4 文体

- ボタン・短いUI: 簡潔な名詞または動作表現。
- 説明・tooltip: 丁寧さより明確さを優先し、英語にない主語や効果を足さない。
- 固有名詞: 文脈がない造語は断定せず `needs_context` でもよい。
- `key_sample` が同一英文を複数用途に使っている場合、全用途で安全な日本語を選ぶ。
- 中国語を曖昧さ解消に使わない。

## 7. 作業手順

1. 正本GitHubからcloneし、`origin/codex/english-localization-workstream` を取得する。
2. そのbranchから `work/otherpc-20260814-a001` branchを作る。
3. packet validatorを実行する。
4. `work/WORKPACK-OTHER-PC.csv` を `returns/translations-otherpc-20260814-a001.csv`
   にコピーする。
5. 返却CSVの末尾3列だけを編集する。
6. return validatorを実行する。
7. 自分のreturn CSVと必要最小限のnote/reportだけをcommitする。
8. assignment branchをpushする。セットアップPRが未mergeなら
   `codex/english-localization-workstream` 向け、merge後なら `main` 向けDraft PRを作る。
   自分ではmergeしない。

PowerShell例:

```powershell
python .\tools\validate_packet.py `
  --snapshot .\SOURCE-SNAPSHOT.json `
  --manifest .\WORKSTREAM-MANIFEST.json `
  --assignments .\work\ASSIGNMENTS-OTHER-PC.csv `
  --workpack .\work\WORKPACK-OTHER-PC.csv `
  --assignment-id otherpc-20260814-a001 `
  --owner other-pc `
  --report .\PACKET-VALIDATION.json

Copy-Item .\work\WORKPACK-OTHER-PC.csv `
  .\returns\translations-otherpc-20260814-a001.csv

python .\tools\validate_return.py `
  --baseline .\work\WORKPACK-OTHER-PC.csv `
  --return-csv .\returns\translations-otherpc-20260814-a001.csv `
  --assignment-id otherpc-20260814-a001 `
  --owner other-pc `
  --report .\RETURN-VALIDATION.json
```

両validatorのexit codeが0でなければ返却しない。

## 8. GitHubでの返却物

通常の返却先:

`returns/translations-otherpc-20260814-a001.csv`

Draft PRに含めてよいもの:

```text
returns/translations-otherpc-20260814-a001.csv
returns/RETURN-VALIDATION-OTHER-PC.json（任意）
returns/RETURN-NOTES-OTHER-PC.md（任意）
```

`RETURN-NOTES.md` には、assignment ID、translated / needs_context /
intentional_unchanged件数、STOPしなかったこと、ゲームを変更していないことを記載する。

branch / Draft PRにゲームファイル、Unity asset、patcher、source audit、Chinese列、assignment外の行、
認証情報、個人情報を含めない。

## 9. STOP条件

次のいずれかで即時STOPする。推測修復しない。

1. AppID、BuildID、原本ハッシュ、source snapshot hashが不一致。
2. manifest/file hash不一致。ZIP fallback使用時はZIP / `CHECKSUMS.txt` 不一致も含む。
3. assignment ID、owner、unit_id、行数が不一致または重複。
4. `chinese` 列または中国語参照資料を検出。
5. immutable 14列が変更されている。
6. CSV parse error、文字化け、列不足・余剰。
7. placeholder、tag、URL、改行、先頭末尾空白の不一致。
8. validatorが存在しない、またはexit codeが非0。
9. ゲーム適用、Unity生成、`main`への直接push/merge、担当外branchの変更を求められた。

単独の英文が曖昧なだけならpacket全体をSTOPせず、その行を `needs_context` にする。

STOP時はassignment ID、項目番号、unit_id、エラー全文、関連ファイルSHA-256、ゲーム未変更を
メインPCへ報告する。

## 10. 返却前チェック

- [ ] この文書を全て読んだ。
- [ ] 正本GitHub、assignment branch、manifest/file hashが一致した。
- [ ] `validate_packet.py` がexit code 0。
- [ ] 中国語を一度も参照していない。
- [ ] immutable列、行数、行順を変更していない。
- [ ] 250行すべてに最終statusを設定した。
- [ ] placeholder / tag / URL / 改行 / 空白を保持した。
- [ ] `needs_context` と `intentional_unchanged` にnoteがある。
- [ ] `validate_return.py` がexit code 0。
- [ ] 許可された返却物だけをassignment branchへcommitした。
- [ ] Draft PRを作り、自分ではmergeしていない。
- [ ] ゲーム、backup、Unity assetを変更していない。

全項目を満たした返却物だけが、メインPCで人間レビュー候補になる。
