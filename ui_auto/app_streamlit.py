from __future__ import annotations

import os

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import requests

from common.config import load_settings

st.set_page_config(page_title="Crypto Event Radar", layout="wide")

s = load_settings()
# NOTE
# - Default: direct API access (split-port mode)
# - Single-URL mode: set CRYPTO_API_URL="http://127.0.0.1:<GATEWAY_PORT>/api"
API_URL = os.getenv("CRYPTO_API_URL", f"http://127.0.0.1:{s.api_port}")
def api_get(path: str, params=None, timeout: int = 10):
    r = requests.get(f"{API_URL}{path}", params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


def api_post(path: str, json_body=None, timeout: int = 120):
    r = requests.post(f"{API_URL}{path}", json=json_body, timeout=timeout)
    r.raise_for_status()
    return r.json()


st.title("코인 이벤트 레이더")
st.caption(f"DB: {s.db_path}")
st.caption(f"API: {API_URL}")


st.markdown("### 버튼 1 (자동 수집 → 중복 제거 → 자동 분류 → 표시)")
run_col1, run_col2 = st.columns([1, 3])
with run_col1:
    run_clicked = st.button("▶ 실행", use_container_width=True)
with run_col2:
    st.write("클릭 1회로 수집/분류를 실행하고, 대시보드/이벤트 탭에 반영합니다.")

if run_clicked:
    try:
        res = api_post("/run_once", timeout=180)
        st.success(f"실행 완료: 수집 {res.get('fetched')} / 분류 {res.get('classified')} (job_id={res.get('job_id')})")
    except Exception as e:
        st.error(f"실행 실패: {e}")


tab_dash, tab_events, tab_sense, tab_docs = st.tabs(["대시보드", "이벤트", "민감도/기여도(Vol Lift)", "API 문서(내장)"])


with tab_dash:
    st.subheader("최근 실행 상태")
    try:
        status = api_get("/status", timeout=10)
        last = status.get("last_job")

        c1, c2, c3, c4 = st.columns(4)
        raw_cnt = int(status.get("raw_cnt") or 0)
        struct_cnt = int(status.get("struct_cnt") or 0)

        error_flag = 0
        fetched_total = 0
        classified_total = 0
        if last:
            error_flag = int(last.get("error_flag") or 0)
            fetched_total = int(last.get("fetched_total") or 0)
            classified_total = int(last.get("classified_total") or 0)

        c1.metric("수집 N(최근 실행)", fetched_total)
        c2.metric("분류 N(최근 실행)", classified_total)
        c3.metric("Raw 총량", raw_cnt)
        c4.metric("Structured 총량", struct_cnt)

        st.markdown("#### 오류 0/1")
        st.write(int(error_flag))

        st.markdown("#### 최근 Job 상세")
        if last:
            st.json(last)
        else:
            st.info("아직 실행된 Job이 없습니다. 버튼 1을 클릭하세요.")

        st.markdown("#### 소스별 수집 건수")
        src_rows = status.get("sources_last") or []
        df_src = pd.DataFrame(src_rows)
        if df_src.empty:
            st.info("소스별 상태가 없습니다.")
        else:
            st.dataframe(df_src, use_container_width=True, height=240)
    except Exception as e:
        st.warning(f"대시보드 로드 실패: {e}")


with tab_events:
    st.subheader("분류 트리 + 이벤트 리스트")
    try:
        tree = api_get("/tree", timeout=10)
        tdf = pd.DataFrame(tree.get("rows", []))
        if tdf.empty:
            st.info("분류 데이터가 없습니다. 버튼 1 실행 후 확인하세요.")
        else:
            # selection controls
            l1_opts = ["(전체)"] + sorted(tdf["l1"].astype(str).unique().tolist())
            sel_l1 = st.selectbox("대분류(l1)", l1_opts, index=0)

            t2 = tdf.copy()
            if sel_l1 != "(전체)":
                t2 = t2[t2["l1"] == sel_l1]

            l2_opts = ["(전체)"] + sorted(t2["l2"].astype(str).unique().tolist())
            sel_l2 = st.selectbox("중분류(l2)", l2_opts, index=0)

            t3 = t2.copy()
            if sel_l2 != "(전체)":
                t3 = t3[t3["l2"] == sel_l2]

            l3_opts = ["(전체)"] + sorted(t3["l3"].astype(str).unique().tolist())
            sel_l3 = st.selectbox("소분류(l3)", l3_opts, index=0)

            # show tree table (filtered)
            st.markdown("#### 분류 트리(카운트)")
            show_df = tdf
            if sel_l1 != "(전체)":
                show_df = show_df[show_df["l1"] == sel_l1]
            if sel_l2 != "(전체)":
                show_df = show_df[show_df["l2"] == sel_l2]
            if sel_l3 != "(전체)":
                show_df = show_df[show_df["l3"] == sel_l3]
            st.dataframe(show_df.sort_values("c", ascending=False), use_container_width=True, height=240)

            # events list
            q = {}
            if sel_l1 != "(전체)":
                q["l1"] = sel_l1
            if sel_l2 != "(전체)":
                q["l2"] = sel_l2
            if sel_l3 != "(전체)":
                q["l3"] = sel_l3
            q["limit"] = 200

            st.markdown("#### 이벤트 리스트(원문/시간/소스)")
            ev = api_get("/events", params=q, timeout=10)
            edf = pd.DataFrame(ev.get("rows", []))
            if edf.empty:
                st.info("해당 라벨에 이벤트가 없습니다.")
            else:
                # compact list
                view_cols = ["published_at", "source", "title", "url", "l1", "l2", "l3", "confidence"]
                cols = [c for c in view_cols if c in edf.columns]
                st.dataframe(edf[cols], use_container_width=True, height=260)

                st.markdown("##### 원문(상세)")
                for _, r in edf.head(30).iterrows():
                    title = str(r.get("title") or "(제목없음)")
                    meta = f"시간: {r.get('published_at')} | 소스: {r.get('source')} | 라벨: {r.get('l1')}/{r.get('l2')}/{r.get('l3')}"
                    with st.expander(title, expanded=False):
                        st.write(meta)
                        if r.get("url"):
                            st.write(r.get("url"))
                        st.write(str(r.get("content") or ""))
    except Exception as e:
        st.warning(f"이벤트 탭 로드 실패: {e}")


with tab_sense:
    st.subheader("라벨×코인 Volatility Lift")
    st.write("예: 이벤트 후 24h 변동성 / 평시 24h 변동성")

    calc_clicked = st.button("Vol Lift 계산/갱신", use_container_width=False)
    if calc_clicked:
        try:
            r = api_post("/compute_impact", timeout=240)
            st.success(f"계산 완료: rows_upserted={r.get('rows_upserted')}")
        except Exception as e:
            st.error(f"계산 실패: {e}")

    try:
        data = api_get("/impact", params={"window_h": 24}, timeout=10)
        df = pd.DataFrame(data.get("rows", []))
        if df.empty:
            st.info("표시할 점수가 없습니다. (Vol Lift 계산/갱신을 먼저 실행하세요)")
        else:
            st.markdown("#### 상위 랭킹")
            st.dataframe(df.head(50), use_container_width=True, height=320)
            st.markdown("#### 라벨(행) × 코인(열)")
            if set(["label_l1", "coin", "lift"]).issubset(df.columns):
                pivot = df.pivot(index="label_l1", columns="coin", values="lift")
                st.dataframe(pivot, use_container_width=True, height=420)
    except Exception as e:
        st.warning(f"민감도 탭 로드 실패: {e}")


with tab_docs:
    st.subheader("API 문서(/api/docs) 내장 보기")

    # UI에서 사용하는 API_URL 기준으로 docs URL을 구성합니다.
    # 단일 URL 모드: http://127.0.0.1:8510/api/docs
    docs_url = API_URL.rstrip("/") + "/docs"

    st.caption("내장 뷰(iframe)로 표시합니다. 화면이 비어있으면 아래 링크로도 확인할 수 있습니다.")
    st.link_button("API 문서 새 탭 열기(대체)", docs_url)

    # NOTE: 브라우저/보안정책에 따라 iframe이 차단될 수 있습니다.
    # 그 경우 위 링크로 확인하세요.
    components.iframe(docs_url, height=900, scrolling=True)
