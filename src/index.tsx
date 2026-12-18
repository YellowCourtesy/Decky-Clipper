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
import { useEffect, useRef, useState } from "react";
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
};
type Encoder = { name: string; label: string; available: boolean };

const getSettings = callable<[], Settings>("get_settings");
const setSettings = callable<[Partial<Settings>], Settings>("set_settings");
const listEncoders = callable<[], Encoder[]>("list_encoders");

const RATE_CONTROLS = [
  { data: "vbr", label: "VBR (variable bitrate)" },
  { data: "cbr", label: "CBR (constant bitrate)" },
  { data: "cqp", label: "CQP (constant quality)" },
];

function EncoderSettings() {
  const [settings, setLocal] = useState<Settings | null>(null);
  const [encoders, setEncoders] = useState<Encoder[]>([]);

  useEffect(() => {
    (async () => {
      setLocal(await getSettings());
      setEncoders(await listEncoders());
    })();
  }, []);

  const update = async (change: Partial<Settings>) => {
    if (settings) setLocal({ ...settings, ...change });
    setLocal(await setSettings(change));
  };

  if (!settings) return null;

  const encoderOptions = (encoders.length ? encoders : [{ name: settings.encoder, label: settings.encoder, available: true }])
    .map((e) => ({ data: e.name, label: e.available ? e.label : `${e.label} (not available)` }));

  return (
    <PanelSection title="Encoding">
      <DropdownItem
        label="Video encoder"
        rgOptions={encoderOptions}
        selectedOption={settings.encoder}
        onChange={(o) => update({ encoder: o.data })}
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
    </PanelSection>
  );
}

function Content() {
  const [isRecording, setIsRecording] = useState(false);
  const [useMicrophone, setUseMicrophone] = useState(false);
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
    focusRef.current?.querySelector<HTMLElement>('button, [role="button"], [tabindex="0"]')?.focus();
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
    <>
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

      <ToggleField
        label="Record microphone"
        checked={useMicrophone}
        onChange={setUseMicrophone}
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
    <EncoderSettings />
    </>
  );
}

export default definePlugin(() => ({
  name: "Decky Clipper",
  titleView: <div className={staticClasses.Title}>Decky Clipper</div>,
  content: <Content />,
  icon: <FaCameraRetro />,
  onDismount() {},
}));
