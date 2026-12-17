import { Minus, Plus, RotateCcw, RotateCw, SquareDashed } from "lucide-react";
import { useId, useMemo } from "react";
import { useTranslation } from "react-i18next";

import { useCommands, type Command } from "../../app/commands";
import { usePreferences } from "../../app/context";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Slider } from "../../components/ui/slider";
import { Tooltip } from "../../components/ui/tooltip";
import { formatLength } from "../../lib/units";
import { VIEWS } from "./scene/camera";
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
  /** How the walls are shown. */
  walls: WallMode;
  /** Called with another way. */
  onWallsChange: (walls: WallMode) => void;
  /** Distance of the section from the front wall (cm), or `null` for no section. */
  sectionCm: number | null;
  /** Called with another section. */
  onSectionChange: (sectionCm: number | null) => void;
  /** Called with what the camera has to do. */
  onMove: (move: CameraMove) => void;
  /** Shows the drawing from the side and from above instead. */
  onDrawing: () => void;
}

/**
 * Everything the mouse can do in the 3D picture, as buttons: ready-made views, turning, zooming,
 * walls and section (SI-01). So it works by keyboard and with gloves too.
 *
 * @param props - State of the picture and its changes.
 * @returns The toolbar.
 */
export function SceneToolbar(props: SceneToolbarProps) {
  const { lengthCm, walls, onWallsChange, sectionCm, onSectionChange, onMove, onDrawing } = props;
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const wallsId = useId();
  const commands = useMemo<Command[]>(
    () => [
      ...VIEWS.map((view) => ({
        id: `scene.${view}`,
        group: t("command.view"),
        label: t("scene.command", { view: t(`scene.views.${view}`) }),
        run: () => {
          onMove({ kind: "view", view });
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
  const section = sectionCm ?? lengthCm;
  return (
    <div
      role="group"
      aria-label={t("scene.controls")}
      className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 rounded-lg bg-surface px-2 py-1 text-surface-foreground shadow-panel"
    >
      <div className="flex flex-wrap items-center justify-center">
        {VIEWS.map((view) => (
          <Button
            key={view}
            variant="ghost"
            className="px-3"
            onClick={() => {
              onMove({ kind: "view", view });
            }}
          >
            {t(`scene.views.${view}`)}
          </Button>
        ))}
        <Button variant="ghost" className="px-3" onClick={onDrawing}>
          <SquareDashed aria-hidden="true" />
          {t("scene.drawing")}
        </Button>
      </div>
      <div className="flex items-center">
        {step(t("scene.turnLeft"), RotateCw, { kind: "turn", by: -TURN })}
        {step(t("scene.turnRight"), RotateCcw, { kind: "turn", by: TURN })}
        {step(t("scene.zoomOut"), Minus, { kind: "zoom", by: 1 / ZOOM })}
        {step(t("scene.zoomIn"), Plus, { kind: "zoom", by: ZOOM })}
      </div>
      <div className="flex items-center gap-3 text-sm">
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
      <Slider
        label={t("scene.section")}
        min={0}
        max={lengthCm}
        step={SECTION_STEP_CM}
        value={section}
        valueText={
          sectionCm === null ? t("scene.noSection") : formatLength(section, units, language)
        }
        onValueChange={(value) => {
          onSectionChange(value >= lengthCm ? null : value);
        }}
      />
    </div>
  );
}
