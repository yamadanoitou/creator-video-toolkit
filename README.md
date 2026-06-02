# creator-video-toolkit

Local tools for creator recordings: generate SRT subtitles, cut silent parts,
and clean Japanese filler words from subtitle text.

This project is for creators who record their own videos or audio and want a
small, scriptable workflow before opening a full video editor.

## Features

- Generate Japanese SRT subtitles with faster-whisper.
- Cut long silent sections from local recordings with ffmpeg.
- Clean common Japanese filler words from SRT text.
- Works on local files; no API keys are required.

## Requirements

- Python 3.10+
- ffmpeg and ffprobe available on `PATH`
- `faster-whisper` for transcription

Install Python dependencies:

```bash
pip install -r requirements.txt
```

Check ffmpeg:

```bash
ffmpeg -version
ffprobe -version
```

## Usage

Generate an SRT file:

```bash
python creator_video_toolkit.py transcribe input.mp4 --output output/input.srt --model large-v3
```

Generate subtitles and clean filler words:

```bash
python creator_video_toolkit.py transcribe input.mp4 --output output/input.srt --clean-fillers
```

Cut silent parts from a recording:

```bash
python creator_video_toolkit.py cut-silence input.mp4 --output output/input_cut.mp4
```

Clean an existing SRT file:

```bash
python creator_video_toolkit.py clean-srt examples/sample.srt --output output/sample.clean.srt
```

## Filler Cleanup

The default Japanese filler list includes simple standalone fillers such as:

- `えっと`
- `えー`
- `あの`
- `その`
- `まあ`

This is text cleanup, not automatic video deletion of filler speech. Cutting
filler speech precisely requires word-level timestamps and is planned as a
future feature.

## Maintainer Notes

This project was extracted from a real local recording workflow and cleaned for
public reuse. The maintainer is the primary developer and uses it to reduce
manual subtitle and rough-cut work.

## Roadmap

- Word-level filler cut lists using faster-whisper timestamps.
- Export edit decision lists for video editors.
- Batch processing for a folder of recordings.
- Optional ASS subtitle output.

## License

MIT

