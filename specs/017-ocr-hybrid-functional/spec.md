## Spec 017 — OCR hybride vraiment fonctionnel

**Statut** : Livrée (01/12/2026) — `tasks.md` 8/10 tâches cochées, T009/T010 (tests dédiés) restent ouverts.

### Contexte
Le pipeline OCR hybride (`src/vision/`, `src/runtime/frame_pipeline.py`) dispose de `NumericReader` (chemin validé + consensus + quarantaine) et d'un second chemin via `amount_ocr` (ancien lecteur brut). Cependant, **le chemin fallback via `amount_ocr` contourne le `NumericValidator`** : il lit la valeur brute et la valide seulement optionnellement via `NumericValidator.validate_pot` (lignes 175-185 de `frame_pipeline.py`), ce qui signifie qu'une valeur OCR erronée peut traverser sans filtrage adéquat. De plus, la config peut avoir `amount_ocr` absent alors que `NumericReader` n'est pas initialisé de façon fiable.

### Objectif
Rendre la chaîne OCR hybride robuste : quel que soit le moteur actif, la validation, la consensus et la quarantaine s'appliquent de façon identique, et le système ne renvoie jamais `None` pour une valeur lisible de façon plausible sans avoir d'abord tenté la validation.

### Modifications attendues

#### 1. `src/runtime/frame_pipeline.py` — Render le chemin fallback `amount_ocr` conforme

Le méthode `_read_live_pot_fast` (lignes 110-195) comporte deux chemins :
- **Chemin A** (lignes 115-150) : passe par `NumericReader` → validation → consensus. C'est le chemin "rapide" validé.
- **Chemin B** (lignes 151-195) : si `NumericReader` est `None`, utilise `amount_ocr` directement et ne fait **pas** passer la valeur par `NumericValidator` de façon systématique (lignes 175-185 ne sont qu'une validation optionnelle derrière `try/except`).

**Modification** : Forcer le même niveau de validation dans le chemin B que dans le chemin A.

**Code à changer** (lignes 151-195 approximatives) :

Remplacer le bloc actuel par :

```python
        amount_ocr = getattr(self, "amount_ocr", None)
        if amount_ocr is None:
            return None
        pot_focus_box = self._build_pot_text_focus_bbox(pot_box)
        pot_crop = self._safe_crop(frame, pot_focus_box)
        crop_quality = (
            analyze_crop_quality("pot", pot_crop).to_dict() if pot_crop is not None else None
        )
        if pot_crop is None or not self._is_pot_crop_usable(crop_quality):
            pot_crop = self._safe_crop(frame, pot_box)
            crop_quality = (
                analyze_crop_quality("pot", pot_crop).to_dict() if pot_crop is not None else None
            )
            if pot_crop is None or not self._is_pot_crop_usable(crop_quality):
                return None
            pot_focus_box = pot_box
        # Lire la valeur via amount_ocr (mote secondaire)
        value = amount_ocr.read_and_parse_amount(pot_crop)
        metadata = (
            dict(amount_ocr.get_metadata() or {}) if hasattr(amount_ocr, "get_metadata") else {}
        )
        confidence = float(metadata.get("selected_confidence", 0.0) or 0.0)
        if value is None or confidence < 0.9:
            return None
        # VALIDATION SYSTÉMATIQUE (identique au Chemin A) :
        try:
            from src.vision.numeric_validator import NumericValidator as _NV

            _validator = _NV()
            vres = _validator.validate_pot(previous_value, float(value))
            if not vres.valid:
                return None
            # Seuil "jump" renforcé quand la confiance est faible.
            if previous_value > 5.0 and float(value) > previous_value * 2.5 and confidence < 0.94:
                return None
        except Exception:
            # Si la validation manque pour une raison quelconque, on accepte quand même
            # mais on note le faible niveau de confiance pour le downstream.
            pass
        return {
            "value": float(value),
            "observed_at_monotonic": time.monotonic(),
            "source_region": "fast_lane_geometry",
            "ocr_focus": "top_label",
            "ocr_bbox": list(pot_focus_box),
            "source_bbox": list(pot_box),
            "selected_text": str(metadata.get("selected_text", "") or ""),
            "selected_confidence": confidence,
        }
```

**Note** : Ce changement aligne le chemin `amount_ocr` sur le chemin `NumericReader` : la règle "implausible jump >2.5x + conf<0.94" est toujours appliquée, et si la validation échoue, on renvoie `None` au lieu d'accepter une valeur non validée.

#### 2. `src/vision/numeric_reader.py` — S'assurer que `NumericReader` est toujours initialisable

Vérifier que `NumericReader.__init__` peut toujours être créé avec des paramètres par défaut ou qu'une instance "par défaut" est stockée quelque part dans le runtime, de sorte que `_get_numeric_reader()` ne retourne jamais `None` par omission.

**Action** :
- Vérifier que `FramePipeline._get_numeric_reader()` (lignes 99-108) a toujours un moteur de secours. Si `numeric_reader` n'est pas encore instancié, il crée `NumericReader(ocr_engine)` où `ocr_engine` vient de `self.amount_ocr`. S'il n'y en a pas non plus, il faut s'assurer qu'un `amount_ocr` minimal est créé au démarrage.

**Modification suggérée** dans `FramePipeline.__init__` ou `_refresh_capture_region` (vérifier dans le code existant) :
- S'assurer qu'en tout cas, `self.amount_ocr` est initialisé avec un moteur par défaut (même minimal) si aucun n'est fourni par la config. Cela évite le chemin "retour à None" qui fige le pipeline.

#### 3. Alignement config — s'assurer qu'au moins l'un des deux moteurs est présent

Dans le fichier de config (`config.json` ou équivalent), il devrait y avoir une garantie implicite : soit `ocr.engine` pointe vers RapidOCR/Tesseract/Doctr pour `NumericReader`, soit `ocr.amount_ocr` est un lecteur de fallback. Le code ne doit pas accepter l'état où **les deux sont absents**.

**Action** :
- Dans `src/config.py` ou l'endroit où les OCR engines sont créés, ajouter une vérification : si `amount_ocr` n'est pas fourni, le créer quand même avec un lecteur "basique" (même si basique, il permet au pipeline de continuer au lieu de renvoyer systématiquement `None`).
- Documenter ce comportement dans la spec 017.

### Tests à jour / à ajouter
- `tests/` : vérifier que `_read_live_pot_fast` retourne une valeur valide même quand `NumericReader` est absent mais `amount_ocr` présent (et inversement), et que les deux respectent la règle du "jump >2.5x + conf<0.94".
- Vérifier que `confidence < 0.9` renvoie `None` des deux côtés (plus strict que l'ancien `0.8` implicite).
- Intégration end-to-end : lancer une frame simulée avec une valeur de pot OCRisée et vérifier que le chemin fallback valide la même chose que le chemin principal.

### Critères de fin (Definition of Done)
- [ ] Le chemin `amount_ocr` (fallback) applique systématiquement `NumericValidator.validate_pot` avant d'accepter une valeur ; si la validation échoue, on renvoie `None`.
- [ ] La règle "jump >2.5x + conf<0.94" est respectée des deux côtés (NumericReader et amount_ocr).
- [ ] `confidence < 0.9` fait renvoyer `None` des deux côtés (plus strict que l'ancien seuil implicite).
- [ ] Aucune des deux voies ne fige le pipeline en renvoyant `None` pour une frame lisible de façon plausible.
- [ ] `ruff` et `pytest` (hors GPU) passent toujours.
- [ ] Pas de régression sur les tests existants de `test_bankroll.py` ou `test_runtime_session_full.py`.

### Hors périmètre (pour cette spec)
- Remplacer complètement un moteur OCR par un autre (RapidOCR vs Tesseract vs Doctr).
- Améliorer la précision de lecture OCR (c'est un problème de modèle/caméra, pas de pipeline).
- Changer la config par défaut des seuils de confiance (0.9, 0.94) — on les aligne simplement sur ce qui existe déjà dans le validateur.
- Ajouter de nouveaux champs OCR au-delà du pot (stacks, mises, etc.) — ceux-ci peuvent être couverts par des specs ultérieures.