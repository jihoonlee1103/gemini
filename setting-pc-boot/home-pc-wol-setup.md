# 집 PC 원격 부팅/종료 세팅 가이드 (안드로이드 공기계 + 디스코드 + WOL)

> **📌 집 컴퓨터의 Gemini(AI 에이전트)에게 보내는 지시사항**
>
> 사용자가 이 문서를 전달하면, 아래 **1단계(자동 진단)** → **2단계(Windows 자동 세팅)** → **3단계(BIOS 안내)** → **4단계(안드로이드 공기계 세팅 안내)** 순서대로 진행해 주세요.
> - PowerShell 명령어로 직접 확인할 수 있는 항목(네트워크 대역, MAC 주소, 메인보드 모델명, 랜카드 WOL 지원 여부, 빠른 시작 상태)은 **직접 실행해서 결과를 요약**해 주세요.
> - 관리자 권한이 필요한 Windows 설정 변경은 사용자에게 안내한 뒤 적용하거나, 관리자 PowerShell용 한 줄 명령어를 제공해 주세요.
> - 마지막에 공기계 앱에 그대로 입력할 수 있도록 **PC IP / MAC 주소 / 브로드캐스트 IP**를 표로 깔끔하게 정리해 주세요.

---

## 목표 구성 요약
- **집 PC**: 방 벽면 랜포트(유선) 연결, 메인보드 내장 랜카드 WOL(Wake-on-LAN) 사용
- **집 공유기**: KT 공유기 (기본 대역 보통 `172.30.1.x`, 게이트웨이 `172.30.1.254`)
- **원격 켜기**: 집에 두고 쓰는 **안드로이드 공기계** (KT Wi-Fi 연결 + 충전기 상시 연결)
  - 밖에서 본계정으로 디스코드 DM/채널에 암호 명령어(예: `!컴켜`) 전송
  - 공기계의 **디스코드(부계정)** 알림을 **`MacroDroid`**가 감지 → **`Wake On Lan`** 앱으로 집 PC에 매직 패킷 발사
- **원격 끄기**: PC가 켜진 상태에서 Chrome 원격 데스크톱 / Parsec / AnyDesk 등으로 접속해 정상 종료

---

## 1단계: 집 PC 자동 진단 (Gemini가 직접 실행)

집 PC에서 아래 PowerShell 명령어를 실행해 환경을 진단해 주세요.

```powershell
# 1) 유선 랜카드, IP, 기본 게이트웨이, MAC 주소 확인
Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | Format-Table Name, InterfaceDescription, MacAddress, LinkSpeed -AutoSize
Get-NetIPConfiguration | Format-List InterfaceAlias, IPv4Address, IPv4DefaultGateway

# 2) 메인보드 제조사 및 모델명 확인 (BIOS 메뉴 안내용)
Get-CimInstance Win32_BaseBoard | Format-List Manufacturer, Product

# 3) 랜카드 WOL 관련 고급 속성 확인
Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | ForEach-Object {
    Write-Host "=== $($_.Name) ==="
    Get-NetAdapterAdvancedProperty -Name $_.Name | Where-Object {
        $_.DisplayName -match 'Wake|Magic|WOL|Shutdown|절전|매직|에너지|EEE|Green'
    } | Format-Table DisplayName, DisplayValue -AutoSize
}

# 4) Windows 빠른 시작(Fast Startup) 활성화 여부 확인 (1이면 켜짐 -> 꺼야 함)
Get-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power" -Name HiberbootEnabled | Select-Object HiberbootEnabled

# 5) Wake 가능한 장치 목록 확인
powercfg /devicequery wake_armed
```

### ⚠️ 진단 체크포인트 (매우 중요!)
1. **네트워크 대역 일치 여부 확인**:
   - PC의 `IPv4DefaultGateway`가 **`172.30.1.254`**(또는 `192.168.x.1` 등 사설 게이트웨이)이고, 안드로이드 공기계가 KT 공유기 Wi-Fi에 붙었을 때 받는 IP와 **앞 세 자리(서브넷)**가 같아야 WOL이 작동합니다.
   - 만약 PC IP가 **공인 IP**(예: `121.x.x.x`, `211.x.x.x`, `59.x.x.x` 등)이거나 공기계 Wi-Fi와 완전히 다른 대역이라면, **방 벽면 랜포트가 KT 공유기를 안 거치고 통신단자함 모뎀/허브에 직결된 상태**입니다.
   - 이 경우 사용자에게 아래 중 하나를 안내하세요:
     - (해결 1) 신발장/통신단자함에서 방 벽면 랜선을 **KT 공유기 LAN 포트 아래**로 연결 변경
     - (해결 2) 배선 변경이 어려우면 WOL 대신 **Wi-Fi 스마트 플러그 + BIOS `Restore on AC Power Loss: Power On`** 또는 **Tuya Wi-Fi PC 전원 스위치 모듈** 사용 권장

---

## 2단계: Windows WOL 설정 (Gemini가 자동 적용 또는 안내)

아래 3가지를 모두 적용해야 PC 종료 상태(S5)에서도 WOL이 안정적으로 작동합니다.

### 2-1. Windows '빠른 시작 켜기(Fast Startup)' 해제 (필수)
빠른 시작이 켜져 있으면 종료 시 S5가 아닌 하이브리드 종료(S4)로 들어가 랜카드 WOL이 먹통이 되는 경우가 많습니다.

```powershell
# 관리자 권한 PowerShell에서 실행
Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power" -Name HiberbootEnabled -Value 0
```
*(수동 경로: 제어판 → 전원 옵션 → 전원 단추 작동 설정 → 현재 사용할 수 없는 설정 변경 → '빠른 시작 켜기' 체크 해제 → 저장)*

### 2-2. 유선 랜카드 WOL 속성 활성화
1단계에서 확인된 유선 랜카드 이름(예: `이더넷`)에 대해 아래 항목을 활성화합니다.

- **장치 관리자 수동 경로**: `Win + X` → 장치 관리자 → 네트워크 어댑터 → 유선 랜카드 더블클릭
  - **고급** 탭:
    - `Wake on Magic Packet` (매직 패킷으로 절전 모드 해제) → **사용 (Enabled)**
    - `Shutdown Wake-On-Lan` (종료 시 Wake-On-Lan, 있는 경우) → **사용 (Enabled)**
    - `Energy-Efficient Ethernet (EEE)` / `Green Ethernet` (있는 경우, 문제 시) → **사용 안 함 (Disabled)**
  - **전원 관리** 탭:
    - `[v]` 전원을 절약하기 위해 컴퓨터가 이 장치를 끌 수 있음
    - `[v]` 이 장치를 사용하여 컴퓨터의 대기 모드를 종료할 수 있음
    - `[v]` 매직 패킷만 컴퓨터의 대기 모드를 종료할 수 있음

*(PowerShell로 `Set-NetAdapterAdvancedProperty` 및 `Enable-NetAdapterPowerManagement`로 적용 가능 — 어댑터 드라이버별 속성명 확인 후 실행)*

### 2-3. 공기계에 입력할 정보 정리 출력
Gemini는 1단계 결과를 바탕으로 아래 표를 채워서 사용자에게 보여주세요.

| 항목 | 값 (Gemini가 채워 넣기) |
|---|---|
| PC 이름 (임의) | 예: `집PC` |
| PC IPv4 주소 | `172.30.1.xxx` |
| 브로드캐스트 IP | `172.30.1.255` *(게이트웨이 대역 끝자리 `.255`)* |
| PC MAC 주소 | `XX:XX:XX:XX:XX:XX` |
| WOL 포트 | `9` (기본값) |

---

## 3단계: 메인보드 BIOS 설정 (사용자가 재부팅 후 직접 설정)

Gemini는 1단계에서 확인된 **메인보드 제조사(`Win32_BaseBoard`)**에 맞는 정확한 진입 키와 메뉴 경로를 안내해 주세요.

- **공통 핵심 2가지**:
  1. **WOL / PCI-E 깨우기 기능 켜기 (`Enabled`)**
  2. **대기전력 차단 기능(`ErP Ready` / `Deep Sleep`) 끄기 (`Disabled`)** *(켜져 있으면 종료 시 랜포트 전원이 완전히 끊겨 WOL 불가)*

- **제조사별 참고 경로**:
  - **ASUS**: `Advanced` → `APM Configuration` → `Power On By PCI-E` (**Enabled**), `ErP Ready` (**Disabled**)
  - **MSI**: `Settings` → `Advanced` → `Wake Up Event Setup` → `Resume By PCI-E Device` (**Enabled**) / `Power Management Setup` → `ErP Ready` (**Disabled**)
  - **GIGABYTE**: `Settings` → `Platform Power` → `Wake on LAN` (**Enabled**), `ErP` (**Disabled**)
  - **ASRock**: `Advanced` → `ACPI Configuration` → `PCIE Devices Power On` (**Enabled**), `Deep Sleep` (**Disabled**)

- **확인 팁**: BIOS 저장 후 PC를 완전히 껐을 때, **본체 뒤쪽 랜선 꽂힌 곳의 LED 불빛이 깜빡이거나 켜져 있으면** 대기전력 공급 성공!

---

## 4단계: 안드로이드 공기계 세팅 (디스코드 + MacroDroid + Wake On Lan)

### 4-1. 사전 수동 부팅 테스트 (자동화 전에 필수!)
1. 안드로이드 공기계를 **집 KT 공유기 Wi-Fi**에 연결
2. Play 스토어에서 **`Wake On Lan`** (개발자: Mike Webb, 무료) 설치
3. 앱 실행 → `+` 버튼 → 집 PC 추가 (자동 검색되거나, 2-3단계 표의 MAC 주소·브로드캐스트 IP 입력)
4. **집 PC를 완전히 종료**한 뒤, 공기계 `Wake On Lan` 앱에서 PC를 눌러 **전원이 켜지는지 확인**
   - ✅ 여기서 켜지면 PC/네트워크 설정은 100% 완료!

### 4-2. 디스코드 알림 연동 (자동화)
> **⚠️ 주의**: 내 폰(본계정)과 공기계가 **같은 디스코드 계정**이면 내가 보낸 메시지에 푸시 알림이 오지 않습니다.
> **공기계에는 디스코드 부계정**을 로그인하고, 본계정과 1:1 DM(또는 둘만 있는 개인 서버)을 사용하세요.

1. 공기계에 **`Discord`**(부계정 로그인) 및 **`MacroDroid`**(무료) 설치
2. **배터리 최적화 해제 (필수 — 안 하면 화면 꺼진 뒤 반응 안 함)**:
   - 공기계 `설정` → `애플리케이션` → **`Discord`**, **`MacroDroid`**, **`Wake On Lan`** 각각 들어가서 **배터리 → 제한 없음**으로 변경
   - 공기계 Wi-Fi 설정에서 절전 시 Wi-Fi 유지(항상 연결 유지) 확인
3. **`MacroDroid`** 매크로 생성:
   - **매크로 이름**: `집PC 원격 부팅`
   - **트리거(빨간색)**: `기기 이벤트` → `알림` → `알림 수신됨`
     - 애플리케이션 선택: **`Discord`**
     - 텍스트 내용: **`포함`** → 원하는 암호 문구 입력 (예: `!컴켜` 또는 나만 아는 고유 문자열)
     - *(처음 설정 시 요구하는 '알림 접근 권한' 허용)*
   - **동작(파란색)**: `애플리케이션` → `Locale/Tasker 플러그인` → **`Wake On Lan`** → 등록해둔 집 PC 선택
   - *(선택 동작)* `알림` → `알림 지우기` → Discord 선택 (알림 쌓임 방지)
   - 저장 후 매크로 활성화 스위치 ON
4. **공기계 운용**:
   - 디스코드 채팅창을 열어둔 상태면 푸시 알림이 안 올 수 있으므로, **홈 화면으로 나와서** 충전기 연결 후 화면을 꺼둡니다.
5. **최종 테스트**:
   - 집 PC 종료 → 내 메인 폰(LTE/5G 데이터 상태)에서 디스코드 부계정에게 `!컴켜` 전송 → 집 PC가 자동으로 켜지면 성공!

---

## 5단계: 원격 접속 및 원격 종료 세팅 (선택)

PC가 켜진 뒤 조작하고 다시 끄기 위해 아래 중 하나를 집 PC에 미리 설치해 두세요.
- **Chrome 원격 데스크톱** (가장 간편, 구글 계정만 있으면 무료)
- **Parsec** (반응속도 최상, 게임/영상 작업 추천)
- **AnyDesk / RustDesk** (가볍고 빠름)

사용이 끝나면 원격 접속 화면에서 평소처럼 **시작 → 전원 → 시스템 종료**로 끄면 됩니다.

---

## 트러블슈팅 체크리스트
- **수동 WOL 테스트가 안 될 때**:
  1. PC 종료 후 본체 뒷면 랜포트 LED가 완전히 꺼져 있다면 → BIOS에서 `ErP` / `Deep Sleep`이 아직 켜져 있거나 `Power On By PCI-E`가 꺼진 것.
  2. PC IP와 공기계 Wi-Fi IP의 앞 세 자리가 다르다면 → 벽면 랜포트가 KT 공유기를 안 거치는 구조(단자함 배선 확인 필요).
  3. Windows '빠른 시작 켜기'가 다시 켜져 있는지 확인 (Windows 업데이트 후 가끔 초기화됨).
- **수동 WOL은 되는데 디스코드는 안 될 때**:
  1. 공기계에서 디스코드 알림이 실제로 상단 바에 뜨는지 확인 (같은 계정 로그인 여부, 방해금지 모드, 채널 알림 음소거 여부 확인).
  2. 공기계에서 `Discord` 앱이 화면에 켜져 있으면 푸시가 안 뜰 수 있으니 홈 화면으로 나가두기.
  3. `MacroDroid` 앱 내 **시스템 로그**에서 트리거가 발동했는지 확인.
  4. `Discord` / `MacroDroid` / `Wake On Lan` 3개 앱 모두 배터리 '제한 없음' 설정 재확인.
