# Pytt — Assistant Personnel Neural, Galaxie 3D & Contrôle PC (Windows)

Assistant personnel local-first pour Windows combinant un **tableau de bord sci-fi en temps réel**, un **visage holographique animé** (synchronisation labiale, clignement asymétrique, micro-gestes, déplaçable & redimensionnable partout), une **Galaxie 3D de vos documents** (ouverture externe en 1 clic, recherche `Ctrl+K`, cartes Holo physiques), des **gestes de la main 21 points HD (MediaPipe 100 % local)**, un **contrôle PC Windows + Computer Use (Agent Souris & Vision + Leçons)**, un **dossier personnel local**, et un **Companion flottant** (`Ctrl + Espace`).

---

## Fonctionnalités principales

- **Dashboard Pytt Neural Command (`http://127.0.0.1:4700`)**
  - Rail supérieur avec onglets **Hybride · HUD · Galaxie · ✋ Gestes**, recherche Galaxie `Ctrl+K`, bascule **`⊞ HUD / Épuré`** et tiroir **`⚙ Paramètres`**.
  - 6 panneaux temps réel : **Système PC** (RAM, C:, D:), **Galaxie & Savoir** (constellations cliquables), **Activité en Direct** (Boîte Noire + latence), **Cerveau & Voix**, **Priorités du Jour** (habitudes cliquables + rappels) et **Statut Neural**.
- **Visage holographique animé & Companion**
  - Tête animée mi-humaine / mi-cybernétique à 60 FPS (bouche 3 bandes élastiques, clignement, suivi du regard), **déplaçable** au glisser-déposer et **redimensionnable** (`35 % → 215 %`, molette, poignée `⤢`, gestes 1/2 mains, voix).
  - **Pytt Companion** (`companion.py` · `Ctrl + Espace`) : logo flottant transparent toujours au premier plan + mini-barre rapide.
- **Cerveau hybride, Voix & Fiabilité**
  - **Cerveau** : Groq (`openai/gpt-oss-120b`, < 1 s) avec bascule automatique 100 % hors-ligne sur **Ollama** (`qwen2.5:1.5b` / `qwen3.5:4b`).
  - **Voix & Oreilles** : Fish Audio + fallback local **Piper** (`fr_FR-tom-medium`), transcription **Whisper FR** (`faster-whisper` local / Groq Turbo), micro manuel par défaut (`🎙 Micro` ou `Alt+M`).
  - **Sécurité & fiabilité** : **Le Juge** (bloque toute affirmation d'action sans preuve d'outil), filtre anti-écho (`isOwnVoice`), filtre anti-fuite de balises `<tool_call>` et de code en streaming/audio, Boîte Noire locale (`data/action_log.jsonl`).
- **Galaxie 3D & Gestes 21 pts HD (zéro CDN)**
  - Navigation `OrbitControls` fluide sans retour brutal, ouverture externe des fichiers (`↗ Ouvrir` / `📁` / à la voix), cartes holographiques avec inertie & étagère, mode AR & Effets.
  - Suivi webcam `640×360` stabilisé (hystérésis anti-relâchement, grâce `240 ms`, verrou d'ancrage au clic).
- **Contrôle PC Windows & Computer Use**
  - Ouverture d'applis/dossiers/sites avec ciblage précis du navigateur (*« Ouvre Facebook dans Microsoft Edge en privé »*).
  - **Agent Souris + Vision + Zoom** (*« Clique sur… »*, *« Pilote l'écran pour… »*) avec arrêt d'urgence (`Échap` / coin écran) et garde-fous anti-paiement/suppression/CAPTCHA.
  - **Mode « Regarde-moi faire »** pour enregistrer et rejouer des routines souris.
- **Dossier personnel, Assistant de configuration & Confidentialité**
  - **Assistant de 1er démarrage en 4 étapes** (*Profil / import `.md`*, *Cerveau & Voix + test clé Groq*, *Galaxie 3D*, *Test micro & lancement*) : s'ouvre automatiquement chez un nouvel utilisateur, ou à tout moment via **⚙ Paramètres → Profil → 🧭 Assistant de config** (`/?setup=1`).
  - Import/édition en 1 clic de votre profil personnel dans `data/user_profile.md`, recherche intelligente par section, strictement ignoré par Git et jamais embarqué dans l'installateur.

---

## Installateur Windows autonome (`.exe`)

Pytt peut être compilé en **installateur Windows grand public (`Pytt-Setup-1.0.0.exe`)** qui embarque `Pytt.exe` et `PyttCompanion.exe` avec **zéro donnée personnelle**. Chaque utilisateur saisit ensuite son propre profil et ses clés API via l'assistant de configuration au premier lancement (les données sont stockées isolément dans `%LOCALAPPDATA%\Pytt\`).

```powershell
# Prérequis optionnel pour l'installateur unique : winget install JRSoftware.InnoSetup
.\build_installer.ps1
```

Sorties générées localement (ignorées par Git) :
- `dist\Pytt\Pytt.exe` + `dist\Pytt\PyttCompanion.exe` (bundle autonome portable)
- `installer_out\Pytt-Setup-1.0.0.exe` (installateur Windows avec raccourcis Bureau, Menu Démarrer et désinstalleur)

---

## Installation depuis les sources (Windows)

```powershell
git clone https://github.com/Pytt007/Pytt.git
cd Pytt
.\install_windows.ps1
```

Puis démarrez Pytt :
- **Interface complète** : `.\start_pytt.ps1` ou double-clic sur le raccourci Bureau **`Pytt`** → `http://127.0.0.1:4700`
- **Pytt Companion (`Ctrl + Espace`)** : `.\launch_pytt_companion.ps1` ou raccourci Bureau **`Pytt Companion`**
- **Clés API (optionnel, sans toucher au code)** : via l'assistant de configuration au 1er lancement ou **⚙ Paramètres → Intégrations / Cerveau**.

---

## Confidentialité & Sécurité Git

Les fichiers suivants sont **strictement exclus par `.gitignore`** et par `pytt.spec` (jamais inclus dans Git ni dans l'installateur `.exe`) :
- `config.json` (clés API et jetons)
- `data/` (`user_profile.md`, mémoire, conversations, habitudes, rappels, leçons, boîte noire)
- `viewer/graph-data.js` (index généré automatiquement à partir de vos fichiers locaux)
- `models/`, `.cache/`, `notes/`, `workspace/`, `build/`, `dist/`, `installer_out/`

> Le serveur écoute uniquement sur `127.0.0.1:4700` (usage personnel local). En mode cloud (Groq / Fish Audio), les requêtes nécessaires à la réponse transitent par leurs API ; passez sur le cerveau local (**Ollama + Piper**) pour un fonctionnement 100 % hors-ligne.

---

## Vérifications automatisées

```powershell
python preflight.py
python regression_tests.py
python drill.py
```
