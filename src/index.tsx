import {
  ButtonItem,
  PanelSection,
  ToggleField,
  DropdownItem,
  SliderField,
  staticClasses,
  Navigation,
  Router,
  showModal,
  ModalRoot,
} from "@decky/ui";
import {
  callable,
  definePlugin,
} from "@decky/api"
import { useEffect, useRef, useState, type ReactNode } from "react";
import { FaCameraRetro } from "react-icons/fa";

const startRecord = callable<[string, boolean], void>("start_record");
const stopRecord = callable("stop_record");
const checkRecordingState = callable<[], boolean>("is_recording");
const listFiles = callable<[], string[]>("list_files");

type Settings = {
  encoder: string;
  rate_control: string;
  bitrate: number;
  qp: number;
  framerate: number;
  mic_separate_track: boolean;
  audio_bitrate: number;
  audio_codec: string;
  opus_rate_control: string;
  aac_rate_control: string;
  aac_vbr_level: number;
};
type AudioRateControl = { name: string; label: string; bitrate: boolean };
type AudioCodec = {
  name: string;
  label: string;
  available: boolean;
  element: string | null;
  bitrate: boolean;
  rate_controls: AudioRateControl[];
};
type Encoder = { name: string; label: string; available: boolean; beta: boolean };
type VbrLevel = { level: number; label: string };

const getSettings = callable<[], Settings>("get_settings");
const setSettings = callable<[Partial<Settings>], Settings>("set_settings");
const listEncoders = callable<[], Encoder[]>("list_encoders");
const listAudioCodecs = callable<[], AudioCodec[]>("list_audio_codecs");
const listAacVbrLevels = callable<[], VbrLevel[]>("list_aac_vbr_levels");

const RATE_CONTROLS = [
  { data: "cqp", label: "CQP (constant quality)" },
  { data: "vbr", label: "VBR (variable bitrate)" },
  { data: "cbr", label: "CBR (constant bitrate)" },
];

const AUDIO_BITRATES = [64, 96, 128, 160, 192, 224, 256, 288, 320].map((b) => ({ data: b, label: `${b} kbps` }));

const FRAMERATES = [30, 40, 50, 60, 70, 80, 90].map((f) => ({ data: f, label: `${f} fps` }));

// Collapsible section header, same style as the old "Recording settings" button
function SectionButton({ title, open, onClick }: { title: string; open: boolean; onClick: () => void }) {
  return (
    <ButtonItem layout="below" bottomSeparator={open ? "none" : "standard"} onClick={onClick}>
      {open ? `Hide ${title.toLowerCase()} ▲` : `${title} ▼`}
    </ButtonItem>
  );
}

function SettingsSections({
  useMicrophone,
  setUseMicrophone,
  showAudio,
  setShowAudio,
  showVideo,
  setShowVideo,
}: {
  useMicrophone: boolean;
  setUseMicrophone: (v: boolean) => void;
  showAudio: boolean;
  setShowAudio: (v: boolean) => void;
  showVideo: boolean;
  setShowVideo: (v: boolean) => void;
}) {
  const [settings, setLocal] = useState<Settings | null>(null);
  const [encoders, setEncoders] = useState<Encoder[]>([]);
  const [audioCodecs, setAudioCodecs] = useState<AudioCodec[]>([]);
  const [vbrLevels, setVbrLevels] = useState<VbrLevel[]>([]);

  useEffect(() => {
    (async () => {
      setLocal(await getSettings());
      setEncoders(await listEncoders());
      setAudioCodecs(await listAudioCodecs());
      setVbrLevels(await listAacVbrLevels());
    })();
  }, []);

  const update = async (change: Partial<Settings>) => {
    if (settings) setLocal({ ...settings, ...change });
    setLocal(await setSettings(change));
  };

  const sections = (audio: ReactNode, video: ReactNode) => (
    <>
      <SectionButton title="Audio settings" open={showAudio} onClick={() => setShowAudio(!showAudio)} />
      {showAudio && audio}
      <SectionButton title="Video settings" open={showVideo} onClick={() => setShowVideo(!showVideo)} />
      {showVideo && video}
    </>
  );

  const micToggle = <ToggleField label="Record microphone" checked={useMicrophone} onChange={setUseMicrophone} />;
  if (!settings) return sections(micToggle, null);

  const audioCodecOptions = (audioCodecs.length ? audioCodecs : [{ name: settings.audio_codec, label: settings.audio_codec, available: true }])
    .map((c) => ({ data: c.name, label: c.available ? c.label : `${c.label} (not available)` }));
  // An unavailable codec records as Opus (main.py _audio_encoder), so show Opus's options for it
  const codecInfo = audioCodecs.find((c) => c.name === settings.audio_codec);
  const activeCodec = codecInfo && !codecInfo.available ? audioCodecs.find((c) => c.name === "opus") : codecInfo;
  const activeName = activeCodec?.name ?? settings.audio_codec;
  const rateControls = activeCodec?.rate_controls ?? [];
  const rateKey = activeName === "aac" ? "aac_rate_control" : "opus_rate_control";
  const savedRate = activeName === "aac" ? settings.aac_rate_control : activeName === "opus" ? settings.opus_rate_control : "";
  // Same fallback as main.py: a saved value the encoder doesn't have means its first option
  const currentRate = rateControls.find((r) => r.name === savedRate) ?? rateControls[0];
  const audioHasBitrate = (activeCodec?.bitrate ?? settings.audio_codec !== "flac") && (currentRate?.bitrate ?? true);
  const showVbrLevel = activeCodec?.element === "fdkaacenc" && currentRate?.name === "vbr";

  const encoderOptions = (encoders.length ? encoders : [{ name: settings.encoder, label: settings.encoder, available: true, beta: false }])
    .map((e) => ({ data: e.name, label: !e.available ? `${e.label} (not available)` : e.beta ? `${e.label} (Beta)` : e.label }));

  const audio = (
    <>
      {micToggle}
      <ToggleField
        label="Microphone on separate audio track"
        description="Track 1: game audio, track 2: microphone"
        checked={settings.mic_separate_track}
        disabled={!useMicrophone}
        onChange={(v) => update({ mic_separate_track: v })}
      />
      <DropdownItem
        label="Audio codec"
        rgOptions={audioCodecOptions}
        selectedOption={settings.audio_codec}
        onChange={(o) => update({ audio_codec: o.data })}
      />
      {rateControls.length > 0 && currentRate && (
        <DropdownItem
          label="Audio rate control"
          rgOptions={rateControls.map((r) => ({ data: r.name, label: r.label }))}
          selectedOption={currentRate.name}
          disabled={rateControls.length < 2}
          onChange={(o) => update({ [rateKey]: o.data } as Partial<Settings>)}
        />
      )}
      {showVbrLevel && (
        <DropdownItem
          label="AAC VBR level (stereo)"
          rgOptions={vbrLevels.map((l) => ({ data: l.level, label: l.label }))}
          selectedOption={settings.aac_vbr_level}
          onChange={(o) => update({ aac_vbr_level: o.data })}
        />
      )}
      {audioHasBitrate && (
        <DropdownItem
          label="Audio bitrate (stereo)"
          rgOptions={AUDIO_BITRATES}
          selectedOption={settings.audio_bitrate}
          onChange={(o) => update({ audio_bitrate: o.data })}
        />
      )}
    </>
  );

  const video = (
    <>
      <DropdownItem
        label="Video encoder"
        rgOptions={encoderOptions}
        selectedOption={settings.encoder}
        onChange={(o) => update({ encoder: o.data })}
      />
      <DropdownItem
        label="Frame rate"
        rgOptions={FRAMERATES}
        selectedOption={settings.framerate}
        onChange={(o) => update({ framerate: o.data })}
      />
      <DropdownItem
        label="Rate control"
        rgOptions={RATE_CONTROLS}
        selectedOption={settings.rate_control}
        onChange={(o) => update({ rate_control: o.data })}
      />
      {settings.rate_control === "cqp" ? (
        <SliderField
          label="Quantizer (QP)"
          description="Lower is higher quality and bigger files"
          value={settings.qp}
          min={0}
          max={51}
          step={1}
          showValue
          onChange={(v) => update({ qp: v })}
        />
      ) : (
        <SliderField
          label="Bitrate (kbps)"
          description="0 lets the encoder choose"
          value={settings.bitrate}
          min={0}
          max={50000}
          step={500}
          showValue
          onChange={(v) => update({ bitrate: v })}
        />
      )}
    </>
  );

  return sections(audio, video);
}

// Kept outside the component: the side panel content is unmounted and mounted again when a
// dropdown's popup opens and closes, which reset component state (settings section closed,
// microphone toggle off). Module variables live as long as the plugin is loaded.
const panelState = { useMicrophone: false, showAudio: false, showVideo: false };

function Content() {
  const [isRecording, setIsRecording] = useState(false);
  const [useMicrophone, setUseMicrophoneState] = useState(panelState.useMicrophone);
  const [showAudio, setShowAudioState] = useState(panelState.showAudio);
  const [showVideo, setShowVideoState] = useState(panelState.showVideo);
  const setUseMicrophone = (v: boolean) => { panelState.useMicrophone = v; setUseMicrophoneState(v); };
  const setShowAudio = (v: boolean) => { panelState.showAudio = v; setShowAudioState(v); };
  const setShowVideo = (v: boolean) => { panelState.showVideo = v; setShowVideoState(v); };
  const [files, setFiles] = useState<string[]>([]);
  // const files = ["testfile.mkv"];
  const focusRef = useRef<HTMLDivElement>(null);

  const initiateRecording = async () => {
    if (!isRecording) {
      await startRecord(
        Router.MainRunningApp?.display_name ?? "Steam",
        useMicrophone
      );
      Navigation.CloseSideMenus();
    } else {
      await stopRecord();
    }

    setIsRecording(await checkRecordingState());
  };

  useEffect(() => {
    (async () => {
      setIsRecording(await checkRecordingState());
      setFiles(await listFiles());
    })();
    // Only jump to "Start recording" when both settings sections are closed, so returning from a
    // dropdown doesn't move focus away from the settings
    if (!panelState.showAudio && !panelState.showVideo) {
      focusRef.current?.querySelector<HTMLElement>('button, [role="button"], [tabindex="0"]')?.focus();
    }
  }, []);

  const playVideo = async (file: string) => {
    showModal(
      <ModalRoot>
        <div>
          {file}
        </div>
        <video
          src={`http://localhost:8000/${file}`}
          controls
          autoPlay
          style={{
            width: "100%",
            borderRadius: "6px",
            background: "#000",
            maxHeight: "60vh",
          }}
        />
      </ModalRoot>
    );
  };

  return (
    <PanelSection>
      <div ref={focusRef}>
        <ButtonItem
          label="The recording will be saved in ~/Videos/ with the current timestamp"
          layout="below"
          onClick={initiateRecording}
          >
          {isRecording ? "Stop recording" : "Start recording"}
        </ButtonItem>
      </div>

      <SettingsSections
        useMicrophone={useMicrophone}
        setUseMicrophone={setUseMicrophone}
        showAudio={showAudio}
        setShowAudio={setShowAudio}
        showVideo={showVideo}
        setShowVideo={setShowVideo}
      />

      {files.map((file) => (
        <ButtonItem
          key={file}
          onClick={() => playVideo(file)}
          bottomSeparator="none"
          layout="below"
        >
          {file}
        </ButtonItem>
      ))}
    </PanelSection>
  );
}

export default definePlugin(() => ({
  name: "Decky Clipper",
  titleView: <div className={staticClasses.Title}>Decky Clipper</div>,
  content: <Content />,
  icon: <FaCameraRetro />,
  onDismount() {},
}));
