# ffmpeg and ffprobe recipes for checking a Resolve output

<!-- toc:start -->

## Contents

- Ground rules
- Controls
- 1. The file exists and holds bytes
- 2. Facts: codec, size, rate, colour tags
- 3. Length: frames, drift, durations
- 4. Container: box order, edit lists, keyframe gap
- 5. Decode every frame and sample
- 6. Picture: black, frozen, one frame, luma
- 7. Sound: silence, level, channels, loudness, true peak
- 8. Comparison: a still against a render, a remux against its source
- 9. Looking at Resolve itself
- Starting thresholds and their sources
- Not covered

<!-- toc:end -->

## Ground rules

- Every command was run on 2026-10-19 with ffmpeg and ffprobe 6.1.1-3ubuntu5 on generated clips (270x480, 30 fps, 6 s). No Resolve was involved. The "Control" lines quote those runs.
- Variables do not survive between Bash calls: each block starts with `F=<file under test>`. `S=$(mktemp -d)` is the scratch folder for frames and logs, never the render folder.
- `-nostdin` on every ffmpeg call. Without it ffmpeg reads commands from stdin and swallows the rest of a heredoc (seen 2026-10-19).
- `-v error` and read stderr. The exit code is not the decode signal: a corrupt control exited 0 with 15 to 17 error lines, also with `-xerror`.
- `grep` exits 1 when it matches nothing. For the detectors below that is the pass, so an `exit 1` after an empty result is not an error.
- Whole-file passes run under `timeout`. Several ffmpeg calls of the phone-footage reel had no time limit, and its frame reader once blocked on an unread stderr pipe.
- The install's shell is zsh, so the blocks avoid multi-word variables and bash-only syntax (they ran under both shells). The awk programs hold no quote characters inside braces, which avoids the brace-and-quote approval prompt.

## Controls

A threshold is only as good as its control. These make one clip that must pass and six defective twins. They stay in the scratch folder and are never imported into Resolve.

```bash
S=$(mktemp -d)
ffmpeg -nostdin -v error -f lavfi -i "testsrc2=size=270x480:rate=30:duration=6" -f lavfi -i "sine=frequency=440:sample_rate=48000:duration=6" -af "volume=-0.2dB,pan=stereo|c0=c0|c1=c0" -c:v libx264 -pix_fmt yuv420p -g 60 -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv -c:a aac -b:a 128k -movflags +faststart -shortest "$S/good.mp4"
ffmpeg -nostdin -v error -i "$S/good.mp4" -filter_complex "[0:v]split[s][r];[s][r]freezeframes=first=120:last=149:replace=119,drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,2,3)'[v];[0:a]volume=0:enable='between(t,2,3)'[a]" -map "[v]" -map "[a]" -c:v libx264 -pix_fmt yuv420p -g 60 -c:a aac -b:a 128k -movflags +faststart "$S/twin.mp4"
ffmpeg -nostdin -v error -i "$S/good.mp4" -af volume=0 -c:v copy -c:a aac -b:a 128k "$S/silent.mp4"
ffmpeg -nostdin -v error -i "$S/good.mp4" -c copy "$S/nofast.mp4"
head -c 230000 "$S/good.mp4" > "$S/truncated.mp4"
cp "$S/good.mp4" "$S/corrupt.mp4"; head -c 4096 /dev/urandom | dd of="$S/corrupt.mp4" bs=1 seek=200000 conv=notrunc status=none
ffmpeg -nostdin -v error -f lavfi -i "sine=frequency=440:sample_rate=48000:duration=3" -af "pan=stereo|c0=c0|c1=0*c0" "$S/left_only.wav"
```

`twin.mp4` has black and silence from 2 to 3 s and a frozen second from 4 to 5 s. `silent.mp4` is all digital silence behind a normal audio stream. `nofast.mp4` has its `moov` box at the end. `truncated.mp4` and `corrupt.mp4` are cut and damaged copies. `left_only.wav` sounds on the left channel only.

## 1. The file exists and holds bytes

```bash
F=/abs/path/render.mp4
test -s "$F" && stat -c %s "$F"
```

Pass: the size prints. Nothing printed means a missing or empty file. Size alone proves nothing: a 7,505-byte stub with one frame is a valid file. A render stopped with `StopRendering` leaves a partial file (`render-stop-leaves-partial-file`).

## 2. Facts: codec, size, rate, colour tags

```bash
F=/abs/path/render.mp4
ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,avg_frame_rate,sample_rate,channels,bits_per_raw_sample,color_range,color_space,color_transfer,color_primaries:format=format_name,duration,size -of compact "$F"
```

Read: one line per stream plus a `format` line. `codec_name` is the encoder that ran, not the one requested (an `mp3` request came out `pcm_s24be`, `render-audio-codec-true-but-pcm`). A render without sound prints no audio line.
Pass: every field named in a claim equals the request. A "Rec.709 Gamma 2.2" master from Resolve reads `bt709`, `bt470m`, `bt709` for matrix, transfer and primaries; a ProRes `.mov` cannot carry a range tag, so `color_range=unknown` is normal there (measured in the phone-footage reel build).
Control: `good.mp4` prints `h264`, `High`, `yuv420p`, `270x480`, `tv`, `bt709` x3, `30/1` twice, then `aac`, `LC`, `48000`, `2`.
Audio-only files: a 24-bit `wav` written by ffmpeg reads `pcm_s24le` with `bits_per_raw_sample=24` and a `flac` reads `flac`. Resolve writes a 24-bit wav for `lpcm` (`render-audio-only-container`); its ffprobe line is UNTESTED.

## 3. Length: frames, drift, durations

```bash
F=/abs/path/render.mp4
timeout 120 ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_frames,nb_read_frames,duration -of compact "$F"
ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate,avg_frame_rate -of csv=p=0 "$F" | awk -F'[,/]' '{r=$1/$2; v=$3/$4; d=(r-v)/r; if (d<0) d=-d; print r, v; exit (d>0.001)}'; echo "rate gap exit=$?"
ffprobe -v error -show_entries stream=codec_type,duration -of csv=p=0 "$F"
```

Read: `nb_frames` is what the container header claims, `nb_read_frames` what was counted in the packets. The awk line prints the two rates as numbers and exits 1 when they differ by more than 0.1 percent. The last command prints one duration per stream.
Pass: `nb_read_frames` equals the expected count exactly. A render of N timeline frames has `MarkOut - MarkIn + 1 = N` in its job record, because `MarkOut` is the last frame (`render-job-record-check`). Both rates equal. Audio and video durations within one frame.
Control: `good.mp4` reads `nb_frames=180 nb_read_frames=180`, `30 30` exit 0, `6.000000` twice. `truncated.mp4` still reads `nb_frames=180` and a 6 s duration but `nb_read_frames` is about 83, with `partial file` on stderr. A 24 fps clip with three frames dropped (`select='not(between(n,40,42))'`, `-fps_mode vfr`) reads `r_frame_rate=24/1`, `avg_frame_rate=117/5`, awk prints `24 23.4` and exits 1. The 0.001 gap is a starting point to tune.

## 4. Container: box order, edit lists, keyframe gap

```bash
F=/abs/path/delivery.mp4
ffprobe -v trace -i "$F" 2>&1 | grep -o -E "type:'(moov|mdat)' parent:'root'" | head -2
ffprobe -v trace -i "$F" 2>&1 | grep -c -E "type:'(elst|tmcd)'"
ffprobe -v error -select_streams v:0 -skip_frame nokey -show_entries frame=pts_time -of csv=p=0 "$F" | awk -F, 'NR>1 {g=$1-p; if (g>m) m=g} {p=$1} END {print NR, m}'
```

Read: the first line lists the top-level boxes in file order; the second counts edit-list and timecode boxes; the third prints the number of keyframes and the longest gap between them in seconds.
Pass for a delivery mp4: `moov` before `mdat` (the fast-start layout); keyframe gap at most 2.0 s. A ProRes `.mov` master needs neither. Edit lists: report the count. The research gate asks for none, yet a default ffmpeg mp4 carries two, and platform tolerance is UNTESTED (`deliver-edit-lists-ingest`).
Control: `good.mp4` prints `moov`, `mdat`, `2`, `3 2`. `nofast.mp4` prints `mdat` before `moov`. An unfinished or cut file without `moov` fails ffprobe with `moov atom not found` and exit 1, which is also how a render still being written looks.
Default x264 keeps a gap of 250 frames (8.3 s at 30 fps), so a gap check catches an encode that forgot `-g` (`deliver-x264-default-keyint-level`).

## 5. Decode every frame and sample

```bash
F=/abs/path/render.mp4; S=$(mktemp -d)
timeout 300 ffmpeg -nostdin -v error -i "$F" -map 0 -f null - 2> "$S/decode.txt"; echo "exit=$? stderr_lines=$(wc -l < "$S/decode.txt")"
```

Read: the line count, then the first lines of `decode.txt`, which go into the evidence cell.
Pass: zero lines (the research gate for decode: ffmpeg prints nothing). The exit code stays 0 on damage; only a file that cannot be opened exits non-zero (183 with `moov atom not found`).
Control: `good.mp4` gives `exit=0 stderr_lines=0`. `corrupt.mp4` gives `exit=0` with 15 to 17 lines, the damage being random (`Invalid NAL unit size`, `missing picture in access unit`). `truncated.mp4` gives 6 lines ending in `Decoding error`.

## 6. Picture: black, frozen, one frame, luma

```bash
F=/abs/path/render.mp4
timeout 300 ffmpeg -nostdin -hide_banner -nostats -i "$F" -an -vf blackdetect=d=0.2:pic_th=0.98:pix_th=0.10 -f null - 2>&1 | grep -o "black_start.*"
timeout 300 ffmpeg -nostdin -hide_banner -nostats -i "$F" -an -vf freezedetect=n=-60dB:d=0.5 -f null - 2>&1 | grep -o "freeze_[a-z]*: [0-9.]*"
```

Read: intervals in seconds. A black stretch also counts as frozen.
Pass: nothing printed, unless the plan holds black or a freeze. The reel planned freezes (S1, S8), so intervals are compared with the plan, not with zero.
Control: `good.mp4` prints nothing. `twin.mp4` prints `black_start:2 black_end:3.03333 black_duration:1.03333` and freezes 2 to 3.03333 and 3.96667 to 5. The `d` values are minimum lengths, starting points to tune.

One frame by index, then its luma:

```bash
F=/abs/path/render.mp4; S=$(mktemp -d); K=75
ffmpeg -nostdin -v error -y -i "$F" -vf "select='eq(n,$K)'" -frames:v 1 -fps_mode passthrough "$S/frame_$K.png"
ffmpeg -nostdin -v error -i "$S/frame_$K.png" -vf "signalstats,metadata=mode=print:file=-" -f null - | grep -E "YMIN|YAVG|YMAX"
```

Read: minimum, average and maximum luma of that frame; limited-range black reads 16.
Pass: `YAVG` at least 20 and `YMAX - YMIN` at least 20 for a frame that must show content (starting point to tune; a look limit belongs to its project, the reel brackets 40 to 150 between graded and ungraded stills).
Control: frame 75 of `good.mp4` reads `30`, about `123.5`, `213`; frame 75 of `twin.mp4` reads `16`, `16`, `16`.
`select` is exact by index. `-ss TIME -i` is faster and time-based; the reel found it off by one for frame work. Read the PNG with the Read tool when the claim is about content (a title on screen, a crop), and keep the numbers beside the look.

## 7. Sound: silence, level, channels, loudness, true peak

```bash
F=/abs/path/render.mp4
timeout 300 ffmpeg -nostdin -hide_banner -nostats -i "$F" -vn -af silencedetect=noise=-50dB:d=0.5 -f null - 2>&1 | grep -o "silence_[a-z]*: [0-9.]*"
timeout 300 ffmpeg -nostdin -hide_banner -nostats -i "$F" -map 0:a:0 -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume"
timeout 300 ffmpeg -nostdin -hide_banner -nostats -i "$F" -map 0:a:0 -af ebur128=peak=true:framelog=quiet -f null - 2>&1 | sed -n '/Summary:/,$p' | awk '$1=="I:" {i=$2} $1=="Peak:" {p=$2} END {print i, p}'
```

Read: silence intervals; mean and maximum level in dB; integrated LUFS and true peak (the awk prints `I Peak`). Add `-ss START -t LENGTH` before `-i` to measure one window.
Pass: no unplanned silence; `max_volume` above -60 dB (starting point to tune); loudness against the target the claim names.
Control: `good.mp4` prints no silence, `mean_volume: -21.3 dB`, `max_volume: -17.7 dB`, `-19.0 -17.7`. `twin.mp4` prints `silence_start: 2.00546`, `silence_end: 3.008` and `-19.3 -17.7`. `silent.mp4` has a normal audio stream and prints `silence_start: 0`, `silence_end: 6.016`, both volumes `-91.0 dB` and `-70.0 -inf`, the floor for no signal.

One channel at a time:

```bash
F=/abs/path/render.wav
for c in 0 1; do echo -n "c$c "; ffmpeg -nostdin -hide_banner -nostats -i "$F" -af "pan=mono|c0=c$c,volumedetect" -f null - 2>&1 | grep -o "max_volume: .*"; done
```

Control: `left_only.wav` prints `c0 max_volume: -18.1 dB` and `c1 max_volume: -91.0 dB`.

## 8. Comparison: a still against a render, a remux against its source

The frame of a render against a still exported from Resolve for the same timeline frame. K is the render frame index (timeline frame minus the first frame); K-1 and K+1 are the controls.

```bash
F=/abs/path/render.mp4; STILL=/abs/path/still.png; K=45
for k in $((K-1)) $K $((K+1)); do echo -n "frame $k: "; ffmpeg -nostdin -v error -i "$STILL" -i "$F" -filter_complex "[0:v]format=rgb24[a];[1:v]select='eq(n,$k)',setpts=PTS-STARTPTS,scale=in_color_matrix=bt709:in_range=tv,format=rgb24[b];[a][b]blend=all_mode=difference,format=gray,signalstats,metadata=mode=print:key=lavfi.signalstats.YAVG:file=-" -frames:v 1 -f null - | grep -o "YAVG=.*"; done
```

Read: the mean absolute difference in levels (0 to 255) for each of the three frames.
Pass: the own frame K is the smallest by at least 0.25, and at most 2.5 (both the reel's numbers for its content).
Control: a still cut from frame 45 of `good.mp4` reads `0` against frame 45 and `2.35` and `2.29` against frames 44 and 46. On this pattern a frame off by one stays under 2.5, so only the margin rule catches it.
`setpts=PTS-STARTPTS` is required: without it blend pairs the still with nothing and prints the still's own luma. `in_color_matrix=bt709` assumes a BT.709 render (recipe 2); a wrong matrix lifted the same-frame control to 14 levels. Both images must have the same size.

A stream copy that must not touch the picture (a remux to AAC after a FLAC render, `render-aac-not-selectable`):

```bash
BEFORE=/abs/path/rendered.mp4; AFTER=/abs/path/delivered.mp4
for f in "$BEFORE" "$AFTER"; do ffmpeg -nostdin -v error -i "$f" -map 0:v:0 -c copy -f md5 -; done
```

Pass: the two `MD5=` lines are equal. Control: `good.mp4` and a copy remuxed to `.mov` with PCM sound (`-c:v copy -c:a pcm_s16le`) print the same hash; a re-encode of the video (`-c:v libx264 -crf 20`) prints another.

## 9. Looking at Resolve itself

```bash
S=$(mktemp -d)
xwininfo -root -tree
ffmpeg -nostdin -f x11grab -window_id 0x00000000 -i :0.0 -frames:v 1 -vf scale=1920:-1 "$S/resolve.png"
```

Replace the window id with the one `xwininfo` printed for Resolve; it changes between launches. Copied from the sandbox sweep of 2026-10-17 and the phone-footage reel build, not re-run here; only the `-window_id` option of x11grab was checked (`ffmpeg -h demuxer=x11grab`). The dialog check itself is a line of `dvr-doctor status`.

## Starting thresholds and their sources

| Check               | Pass when                                                  | Source or status                                                                                                   |
| ------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Decode              | stderr empty                                               | desk research `delivery_specs`, `qa_gate`; controls above                                                          |
| Frame count         | `nb_read_frames` equals the plan; generator clips within 1 | reel; `assemble-ai-media-clip-length-vs-plan` (UNTESTED)                                                           |
| Frame rate          | `r_frame_rate` equals `avg_frame_rate`                     | `qa_gate`; `assemble-ai-media-avg-fps-drift` (UNTESTED); 0.001 is a starting point                                 |
| Stream lengths      | audio and video within 1 frame                             | `qa_gate`; control 6.016 s against 6.000 s                                                                         |
| Keyframe gap        | at most 2.0 s                                              | `qa_gate`; platform claims UNTESTED                                                                                |
| Colour tags         | all four present, set as asked                             | reel                                                                                                               |
| Black, freeze       | none beyond the plan                                       | starting point to tune; limited-range black is 16                                                                  |
| Silence             | `max_volume` above -60 dB                                  | starting point to tune; digital silence is -91.0 dB                                                                |
| Delivery loudness   | -14 +/- 1 LUFS, true peak at most -1.0 dBTP                | reel delivery QC; a convention, not a platform rule (`deliver-loudness-no-platform-target`)                        |
| Master loudness     | measure and report; Resolve masters are quiet by design    | -19.3 and -18.6 LUFS (`deliver-rendered-master-is-quiet`); the reel's own limit -19.8 to -18.8 comes from its plan |
| Still against frame | own frame smallest by 0.25, at most 2.5                    | reel master check; content-specific                                                                                |

## Not covered

- Audio and video sync offsets: the reel used single-sample clicks and a cross-correlation (`deliver-limiter-needs-latency`), and a flash-and-click test is UNTESTED here (`deliver-use-editlist-0-av-skew`).
- Acceptance by a platform's ingest (`deliver-edit-lists-ingest`, `deliver-meta-reencodes-and-api-size-cap`): UNTESTED.
- A final file's true peak after a limiter: recipe 7 measures it; `deliver-alimiter-true-peak-overshoot` explains why the sample peak is not enough.
