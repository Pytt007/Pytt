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
- **Dossier personnel & Confidentialité**
  - Import/édition en 1 clic de votre profil personnel dans `data/user_profile.md` (**⚙ Paramètres → Profil**), recherche intelligente par section, strictement ignoré par Git.

---

## Installation rapide (Windows)

```powershell
git clone <URL_DU_DEPOT>
cd Jarvis
.\install_windows.ps1
```

Puis démarrez Pytt :
- **Interface complète** : `.\start_pytt.ps1` ou double-clic sur le raccourci Bureau **`Pytt`** → `http://127.0.0.1:4700`
- **Pytt Companion (`Ctrl + Espace`)** : `.\launch_pytt_companion.ps1` ou raccourci Bureau **`Pytt Companion`**
- **Clés API (optionnel, sans toucher au code)** : **⚙ Paramètres → Intégrations / Cerveau** pour ajouter Groq, Fish Audio, OpenAI, Claude ou vos 24 intégrations.

---

## Confidentialité & Sécurité Git

Les fichiers suivants sont **strictement exclus par `.gitignore`** et restent uniquement sur votre machine locale :
- `config.json` (clés API et jetons)
- `data/` (`user_profile.md`, mémoire, conversations, habitudes, rappels, leçons, boîte noire)
- `viewer/graph-data.js` (index généré automatiquement à partir de vos fichiers locaux)
- `models/`, `.cache/`, `notes/`, `workspace/`

> Le serveur écoute uniquement sur `127.0.0.1:4700` (usage personnel local). En mode cloud (Groq / Fish Audio), les requêtes nécessaires à la réponse transitent par leurs API ; passez sur le cerveau local (**Ollama + Piper**) pour un fonctionnement 100 % hors-ligne.

---

## Vérifications automatisées

```powershell
python preflight.py
python regression_tests.py
python drill.py
```
