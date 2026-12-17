"""
MacroProof · 한은 통방 기자회견 데모

한은 통방 기자회견 발언 -> LLM 시장반응 예측 vs 실제 국채선물 반응 비교 (데모)
(BOK press conference remarks -> LLM call on KTB futures direction -> compare with
 the actual 60-minute move after the press conference starts.)

흐름
  1. transcripts/YYYY-MM-DD.txt 에 기자회견 발언(또는 통방문) 텍스트를 넣어둔다
  2. LLM 에게 "이 발언 보고 국채선물이 어느 방향으로 움직일지" 예측시킨다
  3. KTB.csv (3년/10년 국채선물 1분봉) 에서 기자회견 전후 실제 등락을 계산한다
  4. 예측 vs 실제를 붙여서 적중 여부를 본다

실행
  pip install -r requirements.txt
  export ANTHROPIC_API_KEY=...   (Windows: set ANTHROPIC_API_KEY=...)
  python bok_presser_demo.py

KTB.csv 포맷 (탭 구분, 헤더 3줄)
  일자 \t 3년선물 현재가 \t 일자 \t 10년선물 현재가

한계 (분봉 시각 가정)
  - 원본 데이터에 시간 컬럼이 없어서 "1분봉이 빠짐없이 시간순으로 들어있다"고 가정하고
    날짜별로 SESSION_START 부터 1분씩 시각을 붙인다.
  - 데이터가 최신순(역순)이면 ROWS_ASCENDING = False 로 바꿔야 한다.
  - 체결이 없는 분이 빠져 있거나 장 시작 시각이 SESSION_START 와 다르면
    기자회견 구간이 그만큼 어긋난다. 실행 전에 데이터의 첫 행 시각과 행 수를 확인할 것.

다음 단계 (Roadmap)
  - 시간 컬럼 포함해서 다시 내려받기 (시각 가정 제거)
  - 환율/KOSPI 같은 다른 자산도 분봉으로 붙이기
  - 발언을 Q&A 단위로 쪼개서 어느 답변 직후에 움직였는지 보기
  - 여러 통방일로 늘려서 적중률 통계 내기
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal

import anthropic
import pandas as pd
from pydantic import BaseModel, Field

MODEL = "claude-opus-5"
TRANSCRIPT_DIR = Path("transcripts")
KTB_CSV = Path("KTB.csv")

# --- 분봉 시간 가정 (시간 컬럼이 없어서) ---
SESSION_START = time(9, 0)
ROWS_ASCENDING = True          # 첫 행이 09:00 이면 True, 첫 행이 장 마지막이면 False

# --- 반응 측정 구간 ---
PRESSER_START = time(11, 10)   # 총재 기자회견 시작 (통방일 통상 11:10)
WINDOW_MIN = 60                # 기자회견 시작 후 몇 분까지의 변화를 볼지
FLAT_THRESHOLD = 0.03          # 선물가격 변화 절대값이 이 이하면 flat (3Y 0.03 ≈ 1bp 남짓)

ASSETS = {
    "KTB3Y_FUT": "ktb3",
    "KTB10Y_FUT": "ktb10",
}


# ---------------------------------------------------------------------------
# 1. LLM 예측
# ---------------------------------------------------------------------------
Direction = Literal["up", "down", "flat"]


class AssetCall(BaseModel):
    asset: str
    direction: Direction = Field(description="선물 '가격' 방향. up = 금리 하락(강세), down = 금리 상승(약세)")
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(description="한 문장")


class Prediction(BaseModel):
    tone: Literal["hawkish", "neutral", "dovish"]
    tone_score: float = Field(ge=-1, le=1, description="-1(비둘기) ~ +1(매파)")
    summary: str = Field(description="채권시장이 주목할 핵심 메시지 2~3문장")
    calls: list[AssetCall]


SYSTEM = """당신은 한국 채권시장을 보는 이코노미스트다.
한국은행 통화정책방향 기자회견 발언을 읽고, 시장 컨센서스 대비 얼마나 매파/비둘기였는지 판단한 뒤
기자회견 시작 후 약 1시간 동안 3년/10년 국채선물 '가격'이 어느 방향으로 움직일지 예측한다.
(선물가격 상승 = 금리 하락. 비둘기 서프라이즈면 up, 매파 서프라이즈면 down.)
예측은 '발언이 컨센서스보다 어느 쪽으로 서프라이즈였는가'에 근거해야 한다.
확신이 없으면 flat 으로 두고 confidence 를 낮게 줘라."""


def market_context(ktb: pd.DataFrame, event_date: date) -> str:
    """기자회견 시작 시점까지의 가격 수준 (이후 데이터는 넣지 않음 - 룩어헤드 방지)"""
    t0 = datetime.combine(event_date, PRESSER_START)
    day = ktb[(ktb.index.date == event_date) & (ktb.index <= t0)]
    if day.empty:
        return "(가격 데이터 없음)"
    lines = []
    for name, col in ASSETS.items():
        s = day[col].dropna()
        o, cur = float(s.iloc[0]), float(s.iloc[-1])
        lines.append(
            f"- {name}: 시가 {o:.2f}, 기자회견 직전({PRESSER_START:%H:%M}) {cur:.2f} "
            f"(시가 대비 {cur - o:+.2f}), 오전 고/저 {s.max():.2f}/{s.min():.2f}"
        )
    return "\n".join(lines)


def predict(client: anthropic.Anthropic, event_date: date, transcript: str, context: str) -> Prediction:
    user_msg = f"""기자회견 날짜: {event_date}
예측 대상 자산: {", ".join(ASSETS)}

[기자회견 직전까지의 시장 상황]
(통방 결정 직후 오전 가격 움직임. 결정 자체는 이미 반영돼 있다고 보고, 기자회견 발언이 여기서 추가로 어떻게 움직일지 판단할 것)
{context}

[기자회견 발언]
{transcript}
"""
    resp = client.messages.parse(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": user_msg}],
        output_format=Prediction,
    )
    return resp.parsed_output


# ---------------------------------------------------------------------------
# 2. 실제 시장 반응 (KTB.csv)
# ---------------------------------------------------------------------------
def load_ktb(path: Path = KTB_CSV) -> pd.DataFrame:
    """KTB.csv -> index: datetime, columns: ktb3, ktb10"""
    raw = pd.read_csv(path, sep="\t", skiprows=3, header=None, encoding="utf-8")
    df = pd.DataFrame({
        "date": pd.to_datetime(raw[0]).dt.date,
        "ktb3": pd.to_numeric(raw[1], errors="coerce"),
        "ktb10": pd.to_numeric(raw[3], errors="coerce"),
    })
    if not ROWS_ASCENDING:
        df = df.iloc[::-1].reset_index(drop=True)

    # 날짜별로 SESSION_START 부터 1분씩 시각 부여
    stamps = []
    for d, g in df.groupby("date", sort=False):
        base = datetime.combine(d, SESSION_START)
        stamps.extend(base + timedelta(minutes=i) for i in range(len(g)))
    df["ts"] = stamps
    return df.set_index("ts")[["ktb3", "ktb10"]]


def actual_moves(ktb: pd.DataFrame, event_date: date) -> dict[str, dict]:
    """기자회견 시작 시점 가격 vs WINDOW_MIN 분 후 가격"""
    day = ktb[ktb.index.date == event_date]
    if day.empty:
        return {a: {"direction": None, "note": "no data"} for a in ASSETS}

    t0 = datetime.combine(event_date, PRESSER_START)
    t1 = t0 + timedelta(minutes=WINDOW_MIN)
    out = {}
    for name, col in ASSETS.items():
        s = day[col].dropna()
        p0 = s.asof(t0)          # t0 이전 마지막 체결가
        p1 = s.asof(t1)
        if pd.isna(p0) or pd.isna(p1):
            out[name] = {"direction": None, "note": "window out of range"}
            continue
        chg = round(float(p1 - p0), 2)
        if abs(chg) <= FLAT_THRESHOLD:
            d = "flat"
        else:
            d = "up" if chg > 0 else "down"
        out[name] = {
            "direction": d, "chg": chg, "p0": float(p0), "p1": float(p1),
            "day_hi": float(s.max()), "day_lo": float(s.min()),
        }
    return out


# ---------------------------------------------------------------------------
# 3. 비교
# ---------------------------------------------------------------------------
def run():
    client = anthropic.Anthropic()
    ktb = load_ktb()
    print(f"KTB.csv 로드: {len(ktb)} bars, {ktb.index.min()} ~ {ktb.index.max()}")

    files = sorted(TRANSCRIPT_DIR.glob("*.txt"))
    if not files:
        raise SystemExit(f"{TRANSCRIPT_DIR}/ 에 YYYY-MM-DD.txt 형식으로 발언 텍스트를 넣어주세요.")

    rows = []
    for f in files:
        event_date = date.fromisoformat(f.stem)
        transcript = f.read_text(encoding="utf-8")
        print(f"\n=== {event_date} ===")

        context = market_context(ktb, event_date)
        print(context)
        pred = predict(client, event_date, transcript, context)
        print(f"LLM tone: {pred.tone} ({pred.tone_score:+.2f})")
        print(f"요약: {pred.summary}")

        actual = actual_moves(ktb, event_date)

        for call in pred.calls:
            a = actual.get(call.asset, {})
            hit = (a.get("direction") == call.direction) if a.get("direction") else None
            rows.append({
                "date": event_date, "asset": call.asset,
                "tone": pred.tone, "tone_score": pred.tone_score,
                "pred": call.direction, "conf": call.confidence,
                "actual": a.get("direction"), "actual_chg": a.get("chg"),
                "p_presser_start": a.get("p0"), "p_after": a.get("p1"),
                "hit": hit, "reason": call.reason,
            })
            print(f"  {call.asset:10s} pred={call.direction:5s}({call.confidence:.2f})  "
                  f"actual={a.get('direction')} ({a.get('chg')})  hit={hit}")

    df = pd.DataFrame(rows)
    df.to_csv("bok_presser_results.csv", index=False, encoding="utf-8-sig")

    scored = df.dropna(subset=["hit"])
    if len(scored):
        print(f"\n적중률: {scored['hit'].mean():.1%}  (n={len(scored)})")
    print("결과 저장: bok_presser_results.csv")


if __name__ == "__main__":
    run()
