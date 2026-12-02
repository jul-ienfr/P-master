"""Calibration écran ↔ plage HID (spec 021, Phase 5).

Un périphérique HID souris ne connaît pas les pixels : il reçoit une position
logique (0–32767). La projection « absolue » suppose un écran unique à l'origine
(0,0) ; dès qu'il y a plusieurs écrans, un décalage ou un DPI inattendu, cette
supposition est fausse et le clic atterrit ailleurs.

Ce module fournit :

- ``ScreenGeometry`` : identité de l'écran cible (origine, taille, DPI, nom) ;
- ``Calibration.absolute`` : projection directe, suffisante en mono-écran ;
- ``Calibration.from_anchors`` : correction affine calibrée sur trois points
  validés par l'opérateur (multi-écran, mise à l'échelle, cible distante) ;
- ``Calibration.is_stale`` : invalidation dès que la géométrie change.

Une calibration périmée doit **bloquer** l'action, jamais provoquer un clic
approximatif (spec 021, FR-003 et cas limite « changement de résolution »).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

HID_MAX = 32767


@dataclass(frozen=True)
class ScreenGeometry:
    """Identité de la géométrie observée au moment de la calibration."""

    left: int = 0
    top: int = 0
    width: int = 1920
    height: int = 1080
    dpi: int = 96
    device: str = "primary"


@dataclass
class Calibration:
    """Transformation écran → HID, avec sa date et sa méthode."""

    geometry: ScreenGeometry
    method: str = "absolute"  # "absolute" | "affine"
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    # Coefficients affines x_hid = ax*x + bx ; y_hid = ay*y + by (méthode affine).
    ax: float = 0.0
    bx: float = 0.0
    ay: float = 0.0
    by: float = 0.0
    anchors: list[tuple[int, int, int, int]] = field(default_factory=list)

    # --- Construction -----------------------------------------------------
    @classmethod
    def absolute(cls, geometry: ScreenGeometry) -> Calibration:
        """Projection directe : (left, top, w, h) → 0–32767."""
        width = max(1, geometry.width)
        height = max(1, geometry.height)
        return cls(
            geometry=geometry,
            method="absolute",
            ax=HID_MAX / max(1, width - 1),
            bx=0.0,
            ay=HID_MAX / max(1, height - 1),
            by=0.0,
        )

    @classmethod
    def from_anchors(
        cls,
        geometry: ScreenGeometry,
        anchors: list[tuple[int, int, int, int]],
    ) -> Calibration:
        """Correction affine à partir de ≥2 points ``(écran_x, écran_y, hid_x, hid_y)``.

        Deux points suffisent pour une affinité par axe ; trois ou plus
        répartis dans la surface permettent de détecter une erreur grossière.
        """
        if len(anchors) < 2:
            raise ValueError("calibration affine : au moins deux ancres requises")
        calibration = cls.absolute(geometry)
        calibration.method = "affine"
        calibration.anchors = list(anchors)
        calibration.ax, calibration.bx = _fit_axis([(a[0], a[2]) for a in anchors])
        calibration.ay, calibration.by = _fit_axis([(a[1], a[3]) for a in anchors])
        return calibration

    # --- Projection -------------------------------------------------------
    def to_hid(self, screen_x: int, screen_y: int) -> tuple[int, int]:
        """Projette un pixel écran vers la plage HID logique."""
        g = self.geometry
        if self.method == "affine":
            hid_x = self.ax * screen_x + self.bx
            hid_y = self.ay * screen_y + self.by
        else:
            hid_x = self.ax * (int(screen_x) - g.left)
            hid_y = self.ay * (int(screen_y) - g.top)
        return (_clamp_hid(hid_x), _clamp_hid(hid_y))

    def to_pixels(self, hid_x: int, hid_y: int) -> tuple[int, int]:
        """Projection inverse (utilisée par l'asservissement visuel)."""
        g = self.geometry
        if self.method == "affine":
            x = (hid_x - self.bx) / self.ax if self.ax else g.left
            y = (hid_y - self.by) / self.ay if self.ay else g.top
        else:
            x = (hid_x / self.ax if self.ax else g.left) + g.left
            y = (hid_y / self.ay if self.ay else g.top) + g.top
        return (int(round(x)), int(round(y)))

    def max_error_hid(self) -> float:
        """Erreur de projection sur les ancres connues, en unités HID."""
        if not self.anchors:
            return 0.0
        errors = []
        for screen_x, screen_y, hid_x, hid_y in self.anchors:
            px, py = self.to_hid(screen_x, screen_y)
            errors.append(max(abs(px - hid_x), abs(py - hid_y)))
        return float(max(errors))

    # --- Validité ---------------------------------------------------------
    def is_stale(self, geometry: ScreenGeometry) -> bool:
        """Vrai si la géométrie observée ne correspond plus à la calibration."""
        current = self.geometry
        return (
            current.left,
            current.top,
            current.width,
            current.height,
        ) != (geometry.left, geometry.top, geometry.width, geometry.height)

    def require_fresh(self, geometry: ScreenGeometry) -> None:
        if self.is_stale(geometry):
            raise StaleCalibrationError(
                "calibration perimee : la geometrie d'ecran a change "
                f"(calibree {self.geometry.width}x{self.geometry.height}, "
                f"actuelle {geometry.width}x{geometry.height}) — recalibrer avant toute action"
            )

    # --- Persistance ------------------------------------------------------
    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["geometry"] = asdict(self.geometry)
        payload["anchors"] = [list(anchor) for anchor in self.anchors]
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> Calibration:
        geometry = ScreenGeometry(**payload.get("geometry", {}))
        return cls(
            geometry=geometry,
            method=str(payload.get("method", "absolute")),
            created_at=str(payload.get("created_at", "")),
            ax=float(payload.get("ax", 0.0)),
            bx=float(payload.get("bx", 0.0)),
            ay=float(payload.get("ay", 0.0)),
            by=float(payload.get("by", 0.0)),
            anchors=[tuple(int(v) for v in a) for a in payload.get("anchors", [])],
        )

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path) -> Calibration | None:
        target = Path(path)
        if not target.exists():
            return None
        return cls.from_dict(json.loads(target.read_text(encoding="utf-8")))


class StaleCalibrationError(RuntimeError):
    """Calibration absente ou périmée : l'action doit être refusée."""


def _fit_axis(pairs: list[tuple[float, float]]) -> tuple[float, float]:
    """Moindres carrés sur un axe : y = a*x + b, avec repli vertical."""
    n = len(pairs)
    mean_x = sum(p[0] for p in pairs) / n
    mean_y = sum(p[1] for p in pairs) / n
    var_x = sum((p[0] - mean_x) ** 2 for p in pairs)
    if var_x == 0:
        raise ValueError("calibration : ancres dégénérées (même coordonnée écran)")
    cov = sum((p[0] - mean_x) * (p[1] - mean_y) for p in pairs)
    a = cov / var_x
    return a, mean_y - a * mean_x


def _clamp_hid(value: float) -> int:
    return int(max(0, min(HID_MAX, round(value))))
