# 共同作業ルール

## Branch

- 他PC初回: `work/otherpc-20260814-a001`
- メインPC初回: `work/rtx5080-20260814-a001`
- `main` へ直接翻訳をpushしない。
- 1 branch / 1 assignment IDとする。

## 編集範囲

翻訳者が変更してよいのは、自分の返却CSVの次の3列だけです。

- `japanese_translation`
- `translation_status`
- `translator_notes`

`WORKPACK-*.csv` はbaselineなので直接変更せず、`returns/` へコピーして編集します。

## Commit

例:

```text
translate: complete otherpc-20260814-a001
```

翻訳CSV、validation report、必要最小限のreturn noteだけをcommitします。ゲームファイル、
Unity asset、EXE、ZIP、原本audit、認証情報をcommitしません。

## Pull Request

- 最初はDraft PR。
- assignment IDをtitleと本文に含める。
- validator結果を本文に記載する。
- 中国語を参照していないことを明記する。
- mechanical validation後も、日本語レビューが済むまでReady/Mergeにしない。
- mergeはメインPC側の担当者だけが行う。

## STOP

hash、owner、assignment、immutable列、placeholder、tag、URL、改行、空白が一致しない場合は
修復を推測せずSTOPし、Draft PRまたはissueで報告します。
