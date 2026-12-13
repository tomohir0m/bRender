# bRender レンダージョブ プロトコル（brender-job v1）

.blend ファイル 1 つをアップロードするだけで、サーバー側でレンダリングを開始できるようにするための仕様です。
bRender の「8. サーバーレンダー → サーバー用に保存」で、ジョブ情報（マニフェスト）を埋め込んだ .blend のコピーが作られます。

- サーバーは **Blender を起動せずに** マニフェストを読めます（ファイルのバイト列を検索するだけ）。
- レンダリングを担当する作業マシンは、Blender + bRender で .blend を開き、マニフェストどおりに設定してレンダリングします。

---

## 1. 全体の流れ

```
[制作者の Blender + bRender]
  「サーバー用に保存」
   ├─ 外部ファイル（画像・フォント・音声）を同梱（開いているファイルは変更しない）
   ├─ 足りない素材をチェック
   ├─ マニフェストを作成してシーンに埋め込み
   └─ .blend のコピーを保存（埋め込みはコピーにだけ残る）
        │  アップロード
        ▼
[サーバー：受付]  ── Blender 不要
   ├─ .blend からマニフェストを抽出（§3）
   ├─ 検証（§6）
   └─ ジョブ登録・フレーム分割
        ▼
[サーバー：作業マシン]  ── Blender + bRender
   └─ blender -b job.blend --python-expr "...run_cli()" -- --task 0 --out DIR --frames 1-50（§5）
        ▼
[後処理] 動画化・通知など（output.video を参照）
```

---

## 2. 埋め込み形式

マニフェストは **ASCII だけの 1 行 JSON**（キーをソート、空白なし）にし、次の枠で囲んだ文字列として、
シーンのカスタムプロパティ `brender_job` に保存します。

```
BRJOB1:<長さ 8桁16進>:<SHA-256 64桁16進>:<JSON>:BRJOBEND
```

| 部分 | 内容 |
|---|---|
| `BRJOB1:` | 目印（プロトコル v1 の枠） |
| 長さ | JSON 部分のバイト数（16 進 8 桁、ゼロ埋め） |
| SHA-256 | JSON 部分のハッシュ（16 進 64 桁、小文字） |
| JSON | マニフェスト本体。日本語などは `\uXXXX` でエスケープ済みのため ASCII のみ |
| `:BRJOBEND` | 終端 |

- Blender は文字列のカスタムプロパティを .blend の中に**連続したバイト列**として書き込むため、ファイルの中身を検索すれば見つかります。
- 長さとハッシュが一致しないものは無効として扱います（途中で切れた、または改ざんされた枠を誤って読まないため）。

---

## 3. Blender なしでの読み取り手順

参考実装：[`docs/brender_job_reader.py`](brender_job_reader.py)（標準ライブラリのみ。圧縮ファイルは後述）

1. 先頭バイトで形式を判定する
   - `BLENDER` … 非圧縮。そのまま読む
   - `28 B5 2F FD` … zstd 圧縮（Blender 3.0 以降の「圧縮して保存」）。複数フレームを続けて展開する
     （Python 3.14 以降の `compression.zstd`、または `zstandard` パッケージ）
   - `1F 8B` … gzip 圧縮（Blender 3.0 より前）
2. 展開後のバイト列から `BRJOB1:` を探す（ブロック境界をまたぐ場合に備えて、末尾を少し残しながら読み進める）
3. 長さ・区切り文字・終端 `:BRJOBEND` を確認し、JSON 部分の SHA-256 を照合する
4. JSON を読み込み、`protocol == "brender-job"` と `version == 1` を確認する
5. 複数見つかった場合（複数シーンに埋め込まれていた等）は、`job.created` が最も新しいものを使う

```bash
python brender_job_reader.py job.blend          # マニフェストを表示
python brender_job_reader.py job.blend --check  # 終了コード 0=有効 / 2=見つからない / 3=不正・未対応の圧縮
```

> 受付処理を軽くしたい場合は、bRender の「圧縮して保存」をオフ（既定）にしてもらうと、zstd 展開が不要になります。
> 非圧縮ファイルの読み取りは、数百 MB でも 1 秒前後です。

---

## 4. マニフェストの項目

```json
{
  "protocol": "brender-job",
  "version": 1,
  "job": {
    "id": "8f5c…",                      // 保存ごとに新しい UUID
    "name": "dashcam_v3",               // 空欄ならファイル名
    "created": "2026-12-01T10:51:00+00:00",
    "client": { "brender": "0.4.1", "blender": "4.4.3" }
  },
  "scene": "Scene",                     // レンダーするシーン名
  "tasks": [                            // 1 件以上
    { "id": "t1", "camera": "Camera", "type": "animation", "frames": [1, 600, 1] },
    { "id": "t2", "camera": "Cam_B",  "type": "still",     "frame": 120 }
  ],
  "render": {
    "engine": "CYCLES",                 // CYCLES / BLENDER_EEVEE_NEXT など
    "device": "GPU",                    // GPU / ANY
    "samples": 64,                      // Cycles のサンプル数、EEVEE は TAA サンプル数
    "resolution": [1920, 1080, 100],    // 幅, 高さ, 倍率(%)
    "fps": 30.0,
    "denoise": true,                    // Cycles のみ。EEVEE は null
    "motion_blur": true,
    "film_transparent": false,
    "quality": "STANDARD",              // サーバーでの画質 STANDARD / FAST / FILE（v0.5.3 以降。Cycles のみ）
    "adaptive_threshold": 0.02,         // Cycles のノイズの許容値（v0.5.3 以降）
    "caustics": false                   // Cycles のコースティクス（v0.5.3 以降）
  },
  "output": {
    "image_format": "PNG",              // 作業マシンが書き出す連番の形式
    "color_depth": "8",                 // "8" / "16"
    "name_template": "{scene}_{camera}",
    "auto_version": true,
    "video": { "preset": "MP4_HIGH", "container": "mp4", "codec": "h264" }   // 連番のみなら null
  },
  "brender": { "render_style": "PHOTOREAL", "camera_preset": "DASHCAM_WIDE_140", "…": "…" },
  "requirements": {
    "blender_min": "4.4",               // これより古い Blender では実行しない
    "brender_min": "0.4.1",             // 作業マシンの bRender の最低バージョン
    "gpu": true,
    "vram_gb": 8                        // 0 = 指定なし
  },
  "assets": {
    "packed": true,                     // 外部ファイルを同梱したか
    "unpacked_images": [], "missing_images": [],
    "unpacked_fonts": [], "unpacked_sounds": [],
    "linked_libraries": [],             // 他の .blend へのリンク（サーバーには無い）
    "cache_files": [],                  // Alembic / USD などのキャッシュ
    "unpacked_volumes": [],             // OpenVDB など
    "disk_caches": []                   // 流体などのディスクキャッシュ
  },
  "stats": { "frames_total": 601, "objects": 2527 }
}
```

| 項目 | 説明 |
|---|---|
| `tasks[].type` | `animation`（`frames` = [開始, 終了, ステップ]）または `still`（`frame` = 1 枚だけ） |
| `tasks[].camera` | レンダー時にシーンのカメラとして使うオブジェクト名 |
| `brender` | bRender の全設定（「設定を保存（JSON）」と同じ項目）。作業マシンで最初に適用される |
| `assets` | `missing_images` / `linked_libraries` / `cache_files` / `unpacked_volumes` / `disk_caches` のどれかが空でなければ、サーバーで正しく描けない可能性が高い |
| `stats.frames_total` | 全タスクの合計フレーム数（見積もり・課金・上限チェック用） |

**互換性のルール**
- 項目の**追加**は同じ `version` のまま行う。読み取り側は知らない項目を無視する。
- 既存項目の意味の変更・削除は `version` を上げる。サーバーは対応していない `version` を拒否する。

---

## 5. 作業マシンでの実行

作業マシンには Blender と bRender（`requirements.brender_min` 以上）をインストールしておきます。

```bash
blender -b job.blend --python-expr \
  "import bl_ext.user_default.brender.core.render_job as j; j.run_cli()" \
  -- --task 0 --out /data/out/JOBID --frames 1-50 --gpu OPTIX
```

| 引数 | 内容 |
|---|---|
| `--task N` | `tasks` の何番目を描くか（0 始まり、既定 0） |
| `--out DIR` | 出力フォルダ（必須）。`<タスクID>_<カメラ名>_####.png`（静止画は `.png` 1 枚）で書き出す |
| `--frames A-B` | 動画タスクのうち、このマシンが担当するフレーム範囲（フレーム分割用） |
| `--gpu TYPE` | OPTIX / CUDA / HIP / METAL / ONEAPI。指定するとその GPU を使う |

- `run_cli` はマニフェストを読み、`apply_job()` で bRender の設定 → カメラ → エンジン・解像度・サンプル数 → 出力形式の順に適用してからレンダリングします。
- 上書きなし・プレースホルダーありで書き出すため、同じフォルダに複数マシンが書いても衝突せず、途中で止まっても続きから再開できます。
- 自前のスクリプトから使う場合は、`render_job.read_from_file_data()` でマニフェストを取り出し、`render_job.apply_job(manifest, task_index)` で設定だけ当てることもできます。

> `bl_ext.user_default.brender` は、拡張機能として「ユーザー」リポジトリにインストールした場合のモジュール名です。インストール先が違う場合は合わせてください。

---

## 6. サーバー側の検証と安全面

アップロードされる .blend とマニフェストは**信頼できない入力**として扱ってください。

- **自動実行を必ず無効にする**：作業マシンの Blender は `--disable-autoexec` 付き（または自動実行オフの設定）で起動する。.blend 内のスクリプトやドライバーの式を実行させない。
- **Blender は隔離して動かす**：コンテナ・専用ユーザー・ネットワーク制限など。
- **上限チェック**：`render.resolution`、`render.samples`、`stats.frames_total`、`tasks` の数に上限を設ける。
- **パス名を信用しない**：`tasks[].camera`・`output.name_template` などをサーバー側のファイルパスにそのまま使わない（出力先はサーバーが決める）。
- **要件の確認**：`requirements` の Blender / bRender バージョン・GPU・VRAM を満たすマシンにだけ割り当てる。
- **素材の確認**：`assets` に問題がある場合は、受付時に警告またはエラーにする。

---

## 7. 制限事項

- 埋め込みは保存したコピーにだけ残ります。元のファイルには残らないので、内容を変えたら保存し直してください。
- 他の .blend からリンクした素材（アセットブラウザの「リンク」など）は、リンク先が手元にあれば保存時にファイル内へ取り込んで同梱します（v0.5.9 以降）。リンク先が見つからないときは `assets.linked_libraries` に記録されます。
- Alembic / USD キャッシュ、流体などのディスクキャッシュは同梱されません（`assets` に記録されます）。
- マニフェストの改ざん検出はハッシュによる整合性確認だけです。送信者の確認が必要な場合は、アップロード経路で認証してください。
