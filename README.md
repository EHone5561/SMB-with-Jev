# SMB with Jev

[TypeSafe의 Jev](https://docs.typesafe.ai/introduction)가 **슈퍼 마리오 브라더스(NES) 1-1부터 8-4까지**를 플레이하게 만드는 프로젝트입니다.

게임 엔진은 [MitchellSternke/SuperMarioBros-C](https://github.com/MitchellSternke/SuperMarioBros-C)를 씁니다. 원본 6502 코드를 C++로 옮긴 엔진이라 프레임 단위로 멈추고, 상태를 저장했다가 되돌릴 수 있습니다. Jev는 매 결정마다 게임 상태(텍스트)와 지금 고를 수 있는 행동 목록을 받고, 그중 하나를 고릅니다.

> 게임 ROM은 포함되어 있지 않습니다. 직접 가진 원본 ROM을 준비해야 합니다.

## 결과

각 레벨을 타이틀 화면에서 바로 시작해서(목숨 3개) Jev로 시험한 결과, **32개 레벨 모두 클리어**했습니다. 레벨마다 한 번도 죽지 않고 깬 기록도 모두 있습니다.
1-1부터 8-4까지 처음부터 끝까지 이어서 하는 연속 플레이는 아직 시험하지 않았습니다.

## 구조

| 경로 | 내용 |
|---|---|
| `SuperMarioBros-C/` | 원본 엔진 (git 서브모듈, 커밋 `5bb9205`) |
| `patches/smbc-agent.patch` | 엔진 수정분 (아래 참고) |
| `agent/smb_env.py` | 엔진 DLL을 Python에서 쓰는 부분, RAM 주소, 레벨 바로 시작 |
| `agent/game.py` | 행동(매크로), 상태 정보, 미리보기(시뮬레이션), 경로 탐색 |
| `agent/jev_agent.py` | Jev 호출, 결정 기록, 리플레이 저장 |
| `agent/stage_test.py` | 레벨별 병렬 시험 |
| `agent/viewer.py` | Jev가 플레이하는 동안 보여 주는 창 |
| `replays/` | 클리어 기록 (버튼 입력만 담긴 파일) |
| `agent/make_playlist.py` | 레벨마다 무사망 클리어 기록을 골라 재생 목록 작성 |
| `play_jev.bat` / `watch_replay.bat` / `watch_all.bat` / `replay_all.bat` | 실행, 리플레이 보기, 전 레벨 무사망 연속 재생(한 창), 전 레벨 연속 재생(레벨마다 창) |

### 엔진 수정분 (`patches/smbc-agent.patch`)
- **버그 수정:** 상수용 `MemoryAccess`가 함수 인자를 가리키던 문제(최적화 빌드에서 화면이 멈춤), Windows에서 ROM을 텍스트 모드로 읽던 문제, 오디오 형식·버퍼 넘침 문제
- **에이전트용 C 인터페이스** (`source/AgentAPI.cpp` → `smbc_agent.dll`): 한 프레임씩 진행, RAM 읽기·쓰기, 상태 저장·복원
- **상태 저장·복원:** PPU 안에 숨어 있던 함수 정적 변수를 객체 멤버로 옮겨서 상태를 정확히 되돌릴 수 있게 함
- **`smbc.exe --replay`:** 기록한 입력을 재생. 레벨을 골라 시작한 기록은 `<리플레이>.start` 파일을 함께 읽음
- **`smbc.exe --playlist <파일>`:** 리플레이 여러 개를 한 창에서 이어서 재생. 레벨마다 새 엔진으로 시작하고, 타이틀 화면은 건너뛰고, 깃발·성 엔딩은 끝까지 보여 준 뒤 넘어감

## 설치 (Windows)

1. [MSYS2](https://www.msys2.org/)를 설치하고, UCRT64 셸에서 필요한 패키지를 받습니다.
   ```bash
   pacman -S git mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-SDL2 mingw-w64-ucrt-x86_64-boost flex bison
   ```
2. 이 저장소를 받은 뒤 `setup.bat`을 실행합니다. 서브모듈을 받고, 패치를 적용하고, 빌드합니다.
3. ROM을 `SuperMarioBros-C/build/Super Mario Bros. (JU) (PRG0) [!].nes` 이름으로 넣습니다.
4. `.env.example`을 `.env`로 복사하고 TypeSafe API 키를 넣습니다. Python 3이 필요합니다.

## 실행

- **Jev로 플레이:** `play_jev.bat`을 실행합니다. 플레이 화면이 뜨고, 끝나면 소리 있는 리플레이를 볼 수 있습니다.
- **레벨 하나만:**
  ```bash
  cd agent && python jev_agent.py --start 8-4 --lives 3 --live
  ```
- **여러 레벨 병렬 시험:**
  ```bash
  cd agent && python stage_test.py 1-1..8-4 --parallel 8
  ```
- **리플레이:** `watch_replay.bat`에 `.replay` 파일을 끌어다 놓으면 하나를 봅니다.
- **전 레벨 무사망 연속 재생:** `watch_all.bat`을 실행하면 `agent/runs/`의 시험 기록 중 레벨마다 무사망으로 깬 판을 골라 1-1부터 8-4까지 한 창에서 이어 재생합니다(약 18분). 시험 기록은 저장소에 없으므로 먼저 `stage_test.py`로 레벨을 돌려야 합니다.

실행할 때마다 TypeSafe API를 호출합니다. 레벨 하나에 결정 50~200번 정도이고, 요청당 입력이 약 1,700토큰입니다.

## Jev에게 주는 것

Jev가 직접 판단하되, 판단에 필요한 사실은 엔진에서 계산해서 줍니다.

- **상태:** 마리오와 적의 위치·속도, 텍스트 지도, 구멍·벽, 머리 위 공간, 남은 시간 등
- **지금 가능한 행동만:** 땅에서는 달리기·점프 등, 공중에서는 조종만, 물속에서는 헤엄만 줍니다. 스프링, 리프트, 파이프, 미로 성 같은 상황에서는 그에 맞는 행동이 추가됩니다.
- **미리보기:** 각 행동을 세이브 스테이트에서 실제로 돌려 보고 결과를 붙입니다. 예: "Mario dies", "Safe; +3 tiles", "Enters the pipe and comes out somewhere new". 죽는 행동은 안전한 대안이 있으면 아예 빼고 줍니다.
- **경로 탐색 (ROUTE_AHEAD):** 막혔을 때나 미로 성에서 최대 6수까지 탐색한 경로를 하나의 선택지로 줍니다.

### 게임 데이터에서 가져온 것
- **미로 성(4-4, 7-4):** 게임의 루프 데이터(`LoopCmd*`)에서 어느 지점에서 어느 높이의 길로 서 있어야 하는지 읽어서 알려 줍니다.
- **8-4:** 걸어서는 끝없이 되돌려지고, 구간마다 정해진 파이프로만 앞으로 갈 수 있습니다. 엔진에서 파이프를 하나씩 시험해서 찾은 정답 파이프 위치를 코드에 넣었습니다 (`EXIT_PIPES_8_4`).

미리보기와 경로 탐색, 8-4 파이프 위치는 판단의 상당 부분을 엔진이 대신하는 것이기도 합니다. 이 부분을 빼고 Jev만으로 얼마나 하는지는 따로 비교해 보지 않았습니다.
