import { ArrowLeft, ArrowRight, Minus, Plus, SlidersHorizontal, SquareDashed } from "lucide-react";
import { useId, useMemo } from "react";
import { useTranslation } from "react-i18next";

import { useCommands, type Command } from "../../app/commands";
import { usePreferences } from "../../app/context";
import { Button } from "../../components/ui/button";
import { Popover } from "../../components/ui/popover";
import { Select } from "../../components/ui/select";
import { Slider } from "../../components/ui/slider";
import { Switch } from "../../components/ui/switch";
import { Tooltip } from "../../components/ui/tooltip";
import { formatLength } from "../../lib/units";
import { COLOUR_MODES, type ColourMode } from "./colour-modes";
import { VIEWS, type SceneView } from "./scene/camera";
import type { CameraMove } from "./scene/Studio";
import type { WallMode } from "./scene/VehicleModel";

const WALLS: readonly WallMode[] = ["open", "glass", "hidden"];
const ZOOM = 1.3;
const TURN = Math.PI / 8;
const SECTION_STEP_CM = 5;

/** Props of {@link SceneToolbar}. */
export interface SceneToolbarProps {
  /** Length of the cargo space (cm). */
  lengthCm: number;
  /** The ready-made view on screen, or `null` once the user has turned the picture. */
  view: SceneView | null;
  /** How the walls are shown. */
  walls: WallMode;
  /** Called with another way. */
  onWallsChange: (walls: WallMode) => void;
  /** Distance of the section from the front wall (cm), or `null` for no section. */
  sectionCm: number | null;
  /** Called with another section. */
  onSectionChange: (sectionCm: number | null) => void;
  /** Start of a slice along the length (cm), or `null`: the section then starts at the front. */
  sliceFromCm: number | null;
  /** Called with another start (CF-03). */
  onSliceFromChange: (sliceFromCm: number | null) => void;
  /** Called with what the camera has to do. */
  onMove: (move: CameraMove) => void;
  /** Shows the drawing from the side and from above instead. */
  onDrawing: () => void;
  /** How the goods are coloured (SI-04). */
  colourMode: ColourMode;
  /** Called with another colour mode. */
  onColourModeChange: (mode: ColourMode) => void;
  /** Whether load versus capacity is known: not for a refused plan. */
  capacityKnown: boolean;
  /** Whether the centre of gravity is shown (SI-05). */
  centre: boolean;
  /** Called to show or hide it. */
  onCentreChange: (shown: boolean) => void;
}

/**
 * Everything the mouse can do in the 3D picture, as buttons: ready-made views, turning, zooming,
 * walls and section (SI-01). So it works by keyboard and with gloves too.
 *
 * @param props - State of the picture and its changes.
 * @returns The toolbar.
 */
export function SceneToolbar(props: SceneToolbarProps) {
  const { view, onMove, onDrawing } = props;
  const { t } = useTranslation();
  const commands = useMemo<Command[]>(
    () => [
      ...VIEWS.map((name) => ({
        id: `scene.${name}`,
        group: t("command.view"),
        label: t("scene.command", { view: t(`scene.views.${name}`) }),
        run: () => {
          onMove({ kind: "view", view: name });
        },
      })),
      {
        id: "scene.drawing",
        group: t("command.view"),
        label: t("scene.showDrawing"),
        run: onDrawing,
      },
    ],
    [t, onMove, onDrawing],
  );
  useCommands(commands);
  const step = (label: string, Icon: typeof Plus, move: CameraMove) => (
    <Tooltip text={label}>
      <Button
        variant="ghost"
        size="icon"
        aria-label={label}
        onClick={() => {
          onMove({ ...move });
        }}
      >
        <Icon aria-hidden="true" />
      </Button>
    </Tooltip>
  );
  return (
    <div
      role="group"
      aria-label={t("scene.controls")}
      className="mx-auto flex flex-wrap items-center justify-center gap-x-2 rounded-lg bg-surface px-2 py-1 text-surface-foreground shadow-panel"
    >
      <div className="flex flex-wrap items-center justify-center">
        {VIEWS.map((name) => (
          <Button
            key={name}
            variant="ghost"
            aria-pressed={view === name}
            className="px-3 aria-pressed:bg-accent aria-pressed:text-accent-foreground aria-pressed:underline aria-pressed:decoration-2 aria-pressed:underline-offset-8"
            onClick={() => {
              onMove({ kind: "view", view: name });
            }}
          >
            {t(`scene.views.${name}`)}
          </Button>
        ))}
      </div>
      <div className="flex items-center">
        {step(t("scene.turnLeft"), ArrowLeft, { kind: "turn", by: TURN })}
        {step(t("scene.turnRight"), ArrowRight, { kind: "turn", by: -TURN })}
        {step(t("scene.zoomOut"), Minus, { kind: "zoom", by: 1 / ZOOM })}
        {step(t("scene.zoomIn"), Plus, { kind: "zoom", by: ZOOM })}
      </div>
      <div className="flex items-center">
        <Popover
          label={t("scene.display")}
          trigger={
            <Button variant="ghost" className="px-3">
              <SlidersHorizontal aria-hidden="true" />
              {t("scene.display")}
            </Button>
          }
        >
          <Display {...props} />
        </Popover>
        {/* It leaves the 3D view: not one of its views. */}
        <Button variant="ghost" className="px-3" onClick={onDrawing}>
          <SquareDashed aria-hidden="true" />
          {t("scene.drawing")}
        </Button>
      </div>
    </div>
  );
}

function Display({
  lengthCm,
  walls,
  onWallsChange,
  sectionCm,
  onSectionChange,
  sliceFromCm,
  onSliceFromChange,
  colourMode,
  onColourModeChange,
  capacityKnown,
  centre,
  onCentreChange,
}: SceneToolbarProps) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const wallsId = useId();
  const colourId = useId();
  // The scale ends at or behind the doors, whatever the length: its end means "no section".
  const end = Math.ceil(lengthCm / SECTION_STEP_CM) * SECTION_STEP_CM;
  return (
    <>
      <div className="grid gap-1 text-sm">
        <label htmlFor={colourId} className="font-medium">
          {t("colours.mode")}
        </label>
        <Select
          id={colourId}
          value={colourMode}
          onChange={(event) => {
            const next = COLOUR_MODES.find((mode) => mode === event.target.value);
            if (next !== undefined) {
              onColourModeChange(next);
            }
          }}
        >
          {COLOUR_MODES.map((mode) => (
            <option key={mode} value={mode} disabled={mode === "capacity" && !capacityKnown}>
              {t(`colours.modes.${mode}`)}
            </option>
          ))}
        </Select>
        {!capacityKnown && (
          <p className="text-xs text-muted-foreground">{t("colours.capacityRefused")}</p>
        )}
      </div>
      <Switch label={t("scene.centre")} checked={centre} onCheckedChange={onCentreChange} />
      {/* What is drawn over the load above, the vehicle below. */}
      <div className="grid gap-1 border-t border-border pt-3 text-sm">
        <label htmlFor={wallsId} className="font-medium">
          {t("scene.walls")}
        </label>
        <Select
          id={wallsId}
          value={walls}
          onChange={(event) => {
            const next = WALLS.find((mode) => mode === event.target.value);
            if (next !== undefined) {
              onWallsChange(next);
            }
          }}
        >
          {WALLS.map((mode) => (
            <option key={mode} value={mode}>
              {t(`scene.wallModes.${mode}`)}
            </option>
          ))}
        </Select>
      </div>
      {/* A slice: the load between two distances from the front wall (CF-03). */}
      <Slider
        label={t("scene.sliceFrom")}
        min={0}
        max={(sectionCm ?? end) - SECTION_STEP_CM}
        step={SECTION_STEP_CM}
        value={sliceFromCm ?? 0}
        valueText={
          sliceFromCm === null ? t("scene.frontWall") : formatLength(sliceFromCm, units, language)
        }
        onValueChange={(value) => {
          onSliceFromChange(value <= 0 ? null : value);
        }}
      />
      <Slider
        label={t("scene.section")}
        min={(sliceFromCm ?? 0) + SECTION_STEP_CM}
        max={end}
        step={SECTION_STEP_CM}
        value={sectionCm ?? end}
        valueText={
          sectionCm === null ? t("scene.noSection") : formatLength(sectionCm, units, language)
        }
        onValueChange={(value) => {
          onSectionChange(value >= lengthCm ? null : value);
        }}
      />
    </>
  );
}
