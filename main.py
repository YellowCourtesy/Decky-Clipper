import os
import signal
from datetime import datetime
import subprocess
import asyncio
import json
import shlex
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial

import decky


class Plugin:
  _process = None
  _env = {**os.environ, "LD_LIBRARY_PATH":"", "XDG_RUNTIME_DIR":"/run/user/1000"}
  _httpd = None

  # Video encoders the user can pick. "bundled" means the element comes from the
  # GStreamer plugins shipped in the plugin's bin/ folder (built from SteamOS packages),
  # otherwise the system GStreamer is used.
  # Element and property names from GStreamer 1.28 sources: sys/va/gstvah264enc.c, gstvah265enc.c
  # (rate-control cbr/vbr/cqp, bitrate in kbps, qpi/qpp/qpb) and ext/vulkan/vkh264enc.c
  # (rate-control cqp/cbr/vbr, bitrate in kbps, qp-i/qp-p/qp-b). vulkanh265enc only exists in GStreamer 1.29+.
  ENCODERS = {
    "vah264enc":     {"label": "H.264 (VA-API)", "bundled": True,  "upload": "",               "parse": "h264parse", "qp": ("qpi", "qpp", "qpb")},
    "vah265enc":     {"label": "H.265 (VA-API)", "bundled": True,  "upload": "",               "parse": "h265parse", "qp": ("qpi", "qpp", "qpb")},
    "vulkanh264enc": {"label": "H.264 (Vulkan)", "bundled": False, "upload": "vulkanupload ! ", "parse": "h264parse", "qp": ("qp-i", "qp-p", "qp-b")},
    "vulkanh265enc": {"label": "H.265 (Vulkan)", "bundled": False, "upload": "vulkanupload ! ", "parse": "h265parse", "qp": ("qp-i", "qp-p", "qp-b")},
  }
  RATE_CONTROLS = ("cqp", "vbr", "cbr")
  # Steam Deck LCD panel runs 40-60 Hz and OLED up to 90 Hz; the list is Paris's choice (30-90 in steps of 10)
  FRAMERATES = (30, 40, 50, 60, 70, 80, 90)
  DEFAULT_SETTINGS = {
    "encoder": "vah265enc",
    "rate_control": "cqp",
    "bitrate": 0,   # kbps, 0 = let the encoder pick
    "qp": 23,       # used only with cqp
    "framerate": 60,
    "mic_separate_track": False,  # True: microphone goes to its own audio track
    "audio_bitrate": 128,  # kbps, Opus and AAC
    "audio_codec": "opus",
    "opus_rate_control": "cvbr",  # opusenc default bitrate-type is constrained-vbr (gst-inspect-1.0 opusenc, 1.24.2)
    "aac_rate_control": "cbr",    # fdkaacenc default rate-control is cbr
    "aac_vbr_level": 3,           # fdkaacenc default vbr-preset is medium (3)
  }
  # Audio codecs, each with the encoder elements to try in order. All worked in MKV in Paris's
  # Bazzite probe (2026-12-19). The bundled plugins hold no audio encoders, so on SteamOS these
  # come from the system and are tested at load like the video encoders.
  # Bitrate properties, all in bit/s: opusenc "bitrate" (gst-plugins-base ext/opus/gstopusenc.c),
  # fdkaacenc "bitrate" (gst-plugins-bad ext/fdkaac/gstfdkaacenc.c, default rate-control cbr),
  # avenc_aac "bitrate" (gst-libav, FFmpeg bit_rate). flacenc is lossless and has no bitrate.
  AUDIO_CODECS = {
    "opus": {"label": "Opus", "elements": ("opusenc",), "bitrate": True},
    "aac":  {"label": "AAC",  "elements": ("fdkaacenc", "avenc_aac"), "bitrate": True},
    "flac": {"label": "FLAC (lossless)", "elements": ("flacenc",), "bitrate": False},
  }
  # Paris's list; opusenc "bitrate" is in bit/s, range 4000-650000 (gst-plugins-base ext/opus/gstopusenc.c)
  AUDIO_BITRATES = (64, 96, 128, 160, 192, 224, 256, 288, 320)
  # Rate control per encoder element: setting value -> (label, element properties, uses bitrate).
  # opusenc "bitrate-type": cbr / vbr / constrained-vbr (gst-inspect-1.0 opusenc, GStreamer 1.24.2).
  # fdkaacenc "rate-control": cbr / vbr, since 1.22; bitrate only applies with cbr
  # (gstreamer.freedesktop.org/documentation/fdkaac/fdkaacenc.html).
  # avenc_aac: FFmpeg needs AV_CODEC_FLAG_QSCALE for VBR and gst-libav does not offer that flag
  # ("could not set property flags to qscale", gst-libav 1.24.2), so it only has a bitrate.
  AUDIO_RATE_CONTROLS = {
    "opusenc": {
      "cvbr": ("Constrained VBR (bitrate is a cap)", "bitrate-type=constrained-vbr", True),
      "vbr": ("VBR (bitrate is an average)", "bitrate-type=vbr", True),
      "cbr": ("CBR (always the bitrate)", "bitrate-type=cbr", True),
    },
    "fdkaacenc": {
      "cbr": ("CBR (always the bitrate)", "rate-control=cbr", True),
      "vbr": ("VBR (quality level)", "rate-control=vbr", False),
    },
    "avenc_aac": {
      "abr": ("Average bitrate (only option)", "", True),
    },
  }
  # fdkaacenc "vbr-preset" nicks 1-5 (fdkaacenc docs). Stereo ranges are twice the per-channel
  # figures in the FFmpeg wiki Encode/AAC libfdk_aac VBR table.
  AAC_VBR_LEVELS = {
    1: ("very-low", "40-64 kbps"),
    2: ("low", "64-80 kbps"),
    3: ("medium", "96-112 kbps"),
    4: ("high", "128-144 kbps"),
    5: ("very-high", "192-224 kbps"),
  }


  def _bundled_plugin_path(self) -> str:
    return f"{decky.DECKY_PLUGIN_DIR}/bin/gstreamer-1.0"


  def _settings_path(self) -> str:
    return os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")


  async def get_settings(self) -> dict:
    settings = dict(Plugin.DEFAULT_SETTINGS)
    try:
      with open(self._settings_path()) as f:
        settings.update(json.load(f))
    except FileNotFoundError:
      pass
    except Exception as e:
      decky.logger.error(f"Could not read settings: {e}")
    return settings


  async def set_settings(self, settings: dict) -> dict:
    current = await self.get_settings()
    if settings.get("encoder") in Plugin.ENCODERS:
      current["encoder"] = settings["encoder"]
    if settings.get("rate_control") in Plugin.RATE_CONTROLS:
      current["rate_control"] = settings["rate_control"]
    if "bitrate" in settings:
      current["bitrate"] = max(0, min(200000, int(settings["bitrate"])))
    if settings.get("framerate") in Plugin.FRAMERATES:
      current["framerate"] = settings["framerate"]
    if settings.get("audio_bitrate") in Plugin.AUDIO_BITRATES:
      current["audio_bitrate"] = settings["audio_bitrate"]
    if settings.get("audio_codec") in Plugin.AUDIO_CODECS:
      current["audio_codec"] = settings["audio_codec"]
    if settings.get("opus_rate_control") in Plugin.AUDIO_RATE_CONTROLS["opusenc"]:
      current["opus_rate_control"] = settings["opus_rate_control"]
    if settings.get("aac_rate_control") in ("cbr", "vbr"):
      current["aac_rate_control"] = settings["aac_rate_control"]
    if settings.get("aac_vbr_level") in Plugin.AAC_VBR_LEVELS:
      current["aac_vbr_level"] = settings["aac_vbr_level"]
    if "mic_separate_track" in settings:
      current["mic_separate_track"] = bool(settings["mic_separate_track"])
    if "qp" in settings:
      current["qp"] = max(0, min(51, int(settings["qp"])))
    os.makedirs(decky.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
    with open(self._settings_path(), "w") as f:
      json.dump(current, f, indent=2)
    decky.logger.info(f"Saved settings: {current}")
    return current


  _encoder_results = None  # cached per plugin load; the test encodes take a few seconds
  _audio_results = None    # codec name -> working element or None, cached per plugin load


  async def _audio_codec_elements(self) -> dict:
    if Plugin._audio_results is not None:
      return Plugin._audio_results
    result = {}
    for codec, info in Plugin.AUDIO_CODECS.items():
      result[codec] = None
      for element in info["elements"]:
        test = (f"gst-launch-1.0 -q audiotestsrc num-buffers=20 ! audio/x-raw,channels=2,rate=48000 ! "
                f"audioconvert ! {element} ! matroskamux ! fakesink")
        try:
          proc = await asyncio.to_thread(subprocess.run, test, shell=True, env=self._env, capture_output=True, text=True, timeout=20)
          ok = proc.returncode == 0
        except Exception as e:
          decky.logger.error(f"Audio encoder test for {element} failed to run: {e}")
          ok = False
        decky.logger.info(f"Audio encoder {element} works: {ok}")
        if ok:
          result[codec] = element
          break
    Plugin._audio_results = result
    return result


  async def list_audio_codecs(self) -> list[dict]:
    elements = await self._audio_codec_elements()
    result = []
    for c, i in Plugin.AUDIO_CODECS.items():
      element = elements[c]
      controls = Plugin.AUDIO_RATE_CONTROLS.get(element, {})
      result.append({
        "name": c, "label": i["label"], "available": element is not None, "element": element,
        "bitrate": i["bitrate"],
        "rate_controls": [{"name": n, "label": v[0], "bitrate": v[2]} for n, v in controls.items()],
      })
    return result


  async def list_aac_vbr_levels(self) -> list[dict]:
    return [{"level": n, "label": f"{n} ({v[1]})"} for n, v in Plugin.AAC_VBR_LEVELS.items()]


  async def _audio_encoder(self, settings: dict) -> str:
    codec = settings["audio_codec"]
    element = (await self._audio_codec_elements()).get(codec)
    if element is None:
      decky.logger.info(f"Audio codec {codec} not available, using Opus")
      codec, element = "opus", "opusenc"
    if not Plugin.AUDIO_CODECS[codec]["bitrate"]:
      return element
    controls = Plugin.AUDIO_RATE_CONTROLS[element]
    chosen = settings.get(f"{codec}_rate_control")
    if chosen not in controls:
      chosen = next(iter(controls))
    _, props, uses_bitrate = controls[chosen]
    parts = [element]
    if props:
      parts.append(props)
    if uses_bitrate:
      parts.append(f"bitrate={settings['audio_bitrate'] * 1000}")
    elif element == "fdkaacenc":
      parts.append(f"vbr-preset={Plugin.AAC_VBR_LEVELS[settings['aac_vbr_level']][0]}")
    return " ".join(parts)


  # Report which encoders actually work on this system. gst-inspect-1.0 --exists only shows
  # that an element loads: vulkanh264enc on GStreamer 1.28.9 loads but fails on the first
  # frame ("Encode frame error", Paris's Bazzite log 2026-12-18). So encode 2 test frames.
  async def list_encoders(self) -> list[dict]:
    if Plugin._encoder_results is not None:
      return Plugin._encoder_results
    result = []
    for name, enc in Plugin.ENCODERS.items():
      env = dict(self._env)
      if enc["bundled"]:
        env["GST_PLUGIN_PATH"] = self._bundled_plugin_path()
      # 256x256 is inside both encoders' supported range (128-4096, from the vulkanencoder caps log)
      test = (f"gst-launch-1.0 -q videotestsrc num-buffers=2 ! video/x-raw,format=NV12,width=256,height=256,framerate=30/1 ! "
              f"{enc['upload']}{name} ! {enc['parse']} ! fakesink")
      try:
        proc = await asyncio.to_thread(subprocess.run, test, shell=True, env=env, capture_output=True, text=True, timeout=20)
        available = proc.returncode == 0
        if not available:
          decky.logger.info(f"Encoder {name} test failed (exit {proc.returncode}): {(proc.stdout + proc.stderr).strip()[-500:]}")
      except Exception as e:
        decky.logger.error(f"Encoder test for {name} failed to run: {e}")
        available = False
      decky.logger.info(f"Encoder {name} works: {available}")
      result.append({"name": name, "label": enc["label"], "available": available, "beta": not enc["bundled"]})
    Plugin._encoder_results = result
    return result


  def _video_pipeline(self, settings: dict) -> tuple[str, str]:
    enc = Plugin.ENCODERS[settings["encoder"]]
    rc = settings["rate_control"]
    props = [f"rate-control={rc}"]
    if rc == "cqp":
      qp = settings["qp"]
      props += [f"{prop}={qp}" for prop in enc["qp"]]
    elif settings["bitrate"] > 0:
      props.append(f"bitrate={settings['bitrate']}")
    prefix = f"GST_PLUGIN_PATH={shlex.quote(self._bundled_plugin_path())} " if enc["bundled"] else ""
    video = ("pipewiresrc do-timestamp=true target-object=gamescope client-name=Video-capture keepalive-time=50 ! queue ! "
             # videorate gives the encoder a fixed framerate; gamescope's stream reports framerate=0/1 (variable)
             f"videorate ! video/x-raw,format=NV12,framerate={settings['framerate']}/1 ! "
             f"{enc['upload']}{settings['encoder']} {' '.join(props)} ! {enc['parse']} ! mux. ")
    return prefix, video


  async def start_file_server(self):
    if Plugin._httpd:
      return
    try:
      handler = partial(SimpleHTTPRequestHandler, directory="/home/deck/Videos")
      Plugin._httpd = ThreadingHTTPServer(("0.0.0.0", 8000), handler)
    except OSError as e:
      decky.logger.error(f"HTTP server failed: {e}")
      return
    asyncio.create_task(asyncio.to_thread(Plugin._httpd.serve_forever))

    decky.logger.info(f"Serving videos at http://localhost:8000/")


  # Record the gamescope pipewire node
  async def start_record(self, app_name: str, microphone: bool):
    # Generate a gstreamer pipeline
    settings = await self.get_settings()
    envprefix, videopipeline = self._video_pipeline(settings)
    gstreamer = f"{envprefix}gst-launch-1.0 -ve "
    audioenc = await self._audio_encoder(settings)
    gamesource = "pipewiresrc do-timestamp=true stream-properties=props,stream.capture.sink=true client-name=Speaker-capture ! queue ! audio/x-raw,channels=2 ! "
    micsource = "pipewiresrc do-timestamp=true client-name=Microphone-capture ! queue ! "
    # Fixed 48 kHz stereo before every encoder. Without a rate, fdkaacenc let the chain negotiate
    # 8000 Hz and the AAC track was silent (Paris's test file 2026-12-18_21-44-12, ffprobe sample_rate=8000).
    # Without channels=2 the mixer negotiated mono (audiomixer src caps "channels=(int)1" in the 16.11 log).
    audiocaps = "audioconvert ! audioresample ! audio/x-raw,rate=48000"
    if microphone and not settings["mic_separate_track"]:
      # Game audio and mic mixed into one track. audiomixer "latency": "Additional latency in live mode
      # to allow upstream to take longer to produce buffers" (gst-inspect-1.0 audiomixer, default 0).
      # With 0, buffers that pipewiresrc delivers late are dropped: Paris's 2026-12-21_09-58-09 recording
      # (mic off, so the mixer had one input) had a 20-40 ms gap every 75 ms for the whole recording,
      # which points to PipeWire handing over audio in 75 ms bursts. PipeWire's quantum can go up to
      # 8192 samples (170 ms at 48 kHz), so 250 ms covers it. This delays processing, not timestamps.
      audiopipeline = (f"{gamesource}mixer. {micsource}audio/x-raw,channels=2 ! mixer. "
                       f"audiomixer name=mixer latency=250000000 ! audio/x-raw,channels=2 ! {audiocaps},channels=2 ! {audioenc} ! mux. ")
    else:
      # One source per track needs no mixer, so nothing can be dropped for arriving late.
      audiopipeline = f"{gamesource}{audiocaps},channels=2 ! {audioenc} ! mux. "
      if microphone:
        # The mic gets its own encoder; it stays mono.
        # matroskamux numbers tracks in the order the branches appear in the pipeline text (tested with
        # gst-launch 1.24: explicit pad names audio_0/audio_1 did not change it), so this branch goes after
        # the game audio: track 1 game audio, track 2 microphone.
        audiopipeline += f"{micsource}{audiocaps} ! {audioenc} ! mux. "
    filename = f"{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}-{app_name}.mkv"
    filepath = f"{decky.HOME}/Videos/{filename}"
    filecreation = f"matroskamux name=mux ! filesink 'location={filepath}'"

    pipeline = f"{gstreamer}{videopipeline}{audiopipeline}{filecreation}"

    decky.logger.info("Running pipeline: " + pipeline)
    Plugin._process = (subprocess.Popen(pipeline, shell=True, env=self._env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True), filepath)

    asyncio.create_task(asyncio.to_thread(self.log_stdout))
    return


  async def stop_record(self):
    decky.logger.info("Stopping recording.")
    decommission, filepath = Plugin._process
    Plugin._process = None
    decky.logger.info("Sending signal to terminate.")
    decommission.send_signal(signal.SIGINT)
    try:
      decommission.wait(timeout=4)
    except Exception:
      decky.logger.info("Couldn't terminate. Killing.")
      decommission.kill()
    decky.logger.info("Recording stopped.")
    if os.path.getsize(filepath) == 0:
      decky.logger.info("Created file is 0 bytes. Deleting.")
      os.remove(filepath)
    return


  async def is_recording(self) -> bool:
    return Plugin._process != None


  def log_stdout(self):
    process, filepath = Plugin._process
    decky.logger.info("Logging stdout")
    for line in process.stdout:
      decky.logger.info(f"STDOUT: {line.rstrip()}")
    decky.logger.info("End of stdout")
    return


  async def list_files(self) -> list[str]:
    if not Plugin._httpd:
      decky.logger.info("Starting file server")
      await self.start_file_server()
    decky.logger.info("Listing files in ~/Videos")
    return sorted(([f.name for f in os.scandir(f"{decky.HOME}/Videos") if f.is_file()]), reverse=True)








  # Asyncio-compatible long-running code, executed in a task when the plugin is loaded
  async def _main(self):
    # Version lines first, so every log points to one build (DECKY_* names from decky.pyi)
    decky.logger.info(f"Decky-Clipper {decky.DECKY_PLUGIN_VERSION}, Decky Loader {decky.DECKY_VERSION}")
    for cmd in (["gst-launch-1.0", "--version"], ["sh", "-c", ". /etc/os-release && echo \"$PRETTY_NAME\""]):
      try:
        out = subprocess.check_output(cmd, env=self._env, text=True, stderr=subprocess.STDOUT).strip().splitlines()
        decky.logger.info(" / ".join(out))
      except Exception as e:
        decky.logger.info(f"{cmd[0]} version unknown: {e}")
    decky.logger.info("Plugin loaded!")
    # atomupd-manager only exists on SteamOS; Bazzite and other distros don't have it
    for arg, label in (("tracked-variant", "Device variant"), ("tracked-branch", "Release branch")):
      try:
        decky.logger.info(f"{label}: " + subprocess.check_output(["atomupd-manager", arg], text=True).rstrip())
      except Exception:
        pass

  # Function called first during the unload process, utilize this to handle your plugin being stopped, but not
  # completely removed
  async def _unload(self):
    # Ensure that there are no detached processes
    subprocess.run(["killall", "gst-launch-1.0"])
    decky.logger.info("Plugin unloaded!")

  # Function called after `_unload` during uninstall, utilize this to clean up processes and other remnants of your
  # plugin that may remain on the system
  async def _uninstall(self):
    decky.logger.info("Plugin uninstalled!")

  # Migrations that should be performed before entering `_main()`.
  async def _migration(self):
    decky.logger.info("Migrating")
