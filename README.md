<p align="center">
  <img src="installer/kanemotion.png" alt="KaneMotion Logo" width="112" />
</p>

<h1 align="center">KaneMotion — Wallpaper Animation Studio</h1>

<p align="center"><strong>Transformez n'importe quelle illustration statique en fond d'écran animé interactif 60 FPS — 100 % en local grâce à l'IA.</strong></p>

> ### ⬇️ Téléchargement rapide (Windows 10 / 11 — 0 prérequis)
> **[Télécharger KaneMotion-Setup-1.0.1.exe (12 Mo)](https://github.com/Kaynegiordano/KaneMotion/releases/latest/download/KaneMotion-Setup-1.0.1.exe)** — installe automatiquement Python 3.12 portable, PyTorch (CUDA/CPU) et tous les modèles IA.  
> Toutes les versions : **[GitHub Releases](https://github.com/Kaynegiordano/KaneMotion/releases)**

KaneMotion sépare automatiquement le personnage du décor, reconstruit l'arrière-plan manquant, calcule la profondeur 3D et les cartes de normales, synthétise un rig facial neuronal (clignements 4 étapes & regard vivant) et vous laisse sculpter chaque mouvement en temps réel dans un studio WebGL.

---

## Fonctionnalités principales

- **Pipeline IA 100 % local (GPU NVIDIA CUDA ou CPU)** :
  - Détection & découpe de précision (**Grounding-DINO** + **SAM 2.1 Large** + **ViTMatte** pour les mèches fines).
  - Reconstruction propre du décor derrière le personnage (**Big-LaMa**).
  - Profondeur 3D & éclairage dynamique (**Depth-Anything-V2 Large** + Normal Maps).
  - Visage vivant & clignements neuronaux 4 étapes (**LivePortrait**).
- **Studio d'animation WebGL temps réel** :
  - **Zones & Respiration** : respiration organique, gonflement de la poitrine, zones personnalisées synchronisées.
  - **Flux Capillaire & Flux Décor** : pinceau directionnel continu pour cheveux, fumée, eau, nuages, voiles — sans déchirure.
  - **Squelette (Chaînes d'os FK)** & **Épingles pendulaires** (boucles d'oreilles, pendentifs, mèches, rubans).
  - **Détachement de calques**, **Masques peints haute précision** et **↺ Reset** (mode manuel complet avec sauvegarde 1-clic).
  - **Ambiances & Effets** : rayons volumétriques, brume, poussières bokeh, pétales, braises, bulles, parallaxe 3D à la souris.
- **Exports prêts à l'emploi** :
  - **Scène Native Wallpaper Engine** (`.tex` + `scene.json` + shaders HLSL custom + sliders éditables directement dans l'éditeur Wallpaper Engine, avec détection automatique de Steam).
  - **Web Wallpaper** (`index.html` WebGL autonome).
  - **Vidéo boucle parfaite** (MP4 H.264 / NVENC, HEVC, AV1, WebM VP9, ProRes, GIF — FFmpeg inclus).
  - **PSD multi-calques** (Photoshop, Krita, Photopea, GIMP).

---

## Installation (Windows 10 / 11)

### Option 1 — Installateur 1-clic (Recommandé, aucun prérequis)

1. Téléchargez **`KaneMotion-Setup-<version>.exe`** dans la section **[Releases](https://github.com/Kaynegiordano/KaneMotion/releases)**.
2. Lancez le fichier et cliquez sur **Installer**.
   > **Note Windows SmartScreen :** comme l'installateur est indépendant et non signé commercialement, Windows peut afficher *« Windows a protégé votre PC »* au premier lancement. Cliquez sur **Informations complémentaires → Exécuter quand même**.
3. L'installateur s'occupe de tout automatiquement :
   - Python 3.12 portable isolé dans le dossier de l'application ;
   - PyTorch **CUDA** (détection automatique NVIDIA) ou **CPU** ;
   - Toutes les bibliothèques et les modèles IA open-source (~9 à 11 Go) ;
   - Raccourcis Bureau / Menu Démarrer et désinstalleur propre.

### Option 2 — Depuis les sources GitHub

Prérequis : **Python 3.11 ou 3.12** installé avec *"Add python.exe to PATH"*.

```powershell
git clone https://github.com/Kaynegiordano/KaneMotion.git
cd KaneMotion
.\Install.bat
```

Lancez ensuite **KaneMotion** depuis le raccourci du Bureau ou avec `KaneMotion.bat`.

---

## Configuration recommandée

- **OS** : Windows 10 / 11 (64 bits)
- **GPU** : Carte NVIDIA RTX (8 Go VRAM ou plus recommandés — fonctionne aussi sur CPU, plus lent à l'import)
- **Disque** : ~15 Go d'espace libre (Python, PyTorch et modèles IA)
- **Navigateur** : Microsoft Edge ou Google Chrome (utilisé automatiquement en mode fenêtre d'application)

---

## Prise en main rapide

1. **Glissez-déposez** votre illustration (PNG, JPG ou WebP) dans KaneMotion.
2. Attendez l'analyse IA (~15–45 s sur RTX).
3. Ajustez les curseurs, peignez des zones/flux ou cliquez sur **↺ Reset** pour repartir d'une feuille blanche en mode manuel.
4. Cliquez sur **Export WE** (Wallpaper Engine) ou **Export Vidéo**.

Raccourcis utiles : `Tab` / `P` (masquer les panneaux), `H` (mode cinéma plein écran).

---

## Compiler l'installateur `.exe` soi-même

```powershell
python installer/build_setup.py
```

Le fichier autonome est généré dans `installer/dist/KaneMotion-Setup-<version>.exe`.

---

## Crédits & Licence

- Code source **KaneMotion** distribué sous licence **MIT** (voir [LICENSE](LICENSE)).
- Les modèles IA open-source téléchargés automatiquement restent soumis à leurs licences respectives (voir [CREDITS.md](CREDITS.md)).

Créé par **Kaynegiordano**.
