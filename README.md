![Banner](https://github.com/Managor/Decky-Clipper/blob/main/assets/screenshot.jpg?raw=true)
# Decky Clipper

A sequel to the beloved [Decky Recorder](https://github.com/SDH-Stewardship/decky-recorder-fork/tree/main). Built from the ground-up with much of the code cherrypicked from the previous projects.

Decky Clipper uses the PipeWire node provided by Gamescope for recording. On top of recording a game, it allows you to record the Steam UI whenever a game is NOT running. During gameplay the Steam overlay is hidden. Unfortunately this is a limitation of set by Gamescope. Game recording otherwise works exactly like Steam native game recording.

After a clip has been created, it can then be viewed in gamemode from the Decky Clipper side menu. Currently gamescope has a limitation that if the underlying application doesn't send any frames, gamescope will do the same. This leads to a 0-byte file that will get automatically deleted.

Currently only supports direct screencapture with only one file format, but the plan is to expand the functionality in the future.

## Features

- Records the Gamescope screen and game audio to MKV in `~/Videos`, named with the date, time and game.
- Built-in player: recordings are listed in the side menu and play in Game Mode.
- **Audio settings** and **Video settings** buttons under Start recording open and hide each group of settings. Settings are saved between restarts.
- The plugin log starts with the plugin, Decky Loader, GStreamer and OS versions.
- **Audio**
  - Stereo, 48 kHz.
  - **Microphone**: optional, mixed with the game audio or on its own second audio track (track 1 game audio, track 2 microphone).
  - **Codec**: Opus (default), AAC or FLAC (lossless). Each codec is tested when the plugin loads and shown as "(not available)" if it fails; an unavailable codec records as Opus.
  - **Rate control**:
    - Opus: Constrained VBR (default, bitrate is a cap), VBR (bitrate is an average) or CBR.
    - AAC (fdkaacenc): CBR (default) or VBR. VBR replaces the bitrate with quality levels 1-5 (default 3); higher levels mainly keep more high frequencies (cutoff 13 kHz at levels 1-2, 15.75 kHz at 3, about 19.3 kHz at 5).
    - AAC fallback (avenc_aac, used only if fdkaacenc is missing): average bitrate only.
    - FLAC: none (lossless).
  - **Bitrate**: 64-320 kbps for Opus and AAC CBR, default 128.
- **Video**
  - **Encoder**: H.264 or H.265 through VA-API (bundled GStreamer plugin, works on SteamOS and Bazzite), or H.264 / H.265 through Vulkan (system GStreamer).
  - **Encoder check**: each encoder encodes two test frames when the plugin loads. One that fails is shown as "(not available)"; a working Vulkan encoder is shown as "(Beta)".
  - **Frame rate**: 30, 40, 50, 60, 70, 80 or 90 fps. The video is resampled to a fixed frame rate, so files report the right rate.
  - **Rate control**: CQP (constant quality), VBR (variable bitrate) or CBR (constant bitrate).
  - **QP** slider for CQP (0-51, lower is higher quality).
  - **Bitrate** slider for VBR and CBR (0-50,000 kbps, 0 lets the encoder choose).
  - Defaults: H.265 (VA-API), CQP, QP 23, 60 fps.

# Building
Easiest way to build the project is to open it in VSCode, pressing `Ctrl + Shift + P`, selecting "Tasks: Run Task" and then selecting "build". You will need to have docker running and have the user be of the group `docker`. You can check the `tasks.json` file for what this task corresponds to.

# Deploying

To have the "builddeploy" task work is a bit more involved:

- Enable ssh in you Steam Deck with `systemctl start sshd`
- Generate an SSH key with `ssh-keygen -f ~/.ssh/deck -N ""`
- Copy your key to your Deck for automatic login `ssh-copy-id -i ~/.ssh/deck deck@deck_IP`
- Then set up `settings.json` to contain the correct information (it appears after building the project once)

Now running the Task should automatically set up the plugin after building.

# Installation

Either pick the prebuilt zip in [releases](https://github.com/Managor/Decky-Clipper/releases) or use the one you built yourself. Enable Developer mode in decky settings so that you get access to the Instal Plugin from ZIP File setting.
