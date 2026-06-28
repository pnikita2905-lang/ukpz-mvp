import streamlit as st
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')

# --- Настройки страницы и стили ---
st.set_page_config(page_title="УКПЗ Симулятор", layout="wide", page_icon="🛢️")
st.title("УКПЗ: Симулятор управления горизонтальной скважиной")

st.markdown("""
<style>
    [data-testid="stDataFrame"] table { text-align: center !important; }
    [data-testid="stDataFrame"] th { text-align: center !important; }
    [data-testid="stDataFrame"] td { text-align: center !important; }
    .stMarkdown { font-size: 14px; }
</style>
""", unsafe_allow_html=True)

NUM_ZONES = 5
mode = st.radio("Режим работы", ["Добыча (Приток)", "Закачка (ППД)"], horizontal=True)

# --- ВВОД ПАРАМЕТРОВ ---
st.sidebar.header("Параметры по интервалам")
params = []

if mode == "Добыча (Приток)":
    for i in range(NUM_ZONES):
        with st.sidebar.expander(f"Интервал {i+1}"):
            # Ползунок давления удален
            t = st.slider("Температура (°C)", 0.0, 60.0, 20.0, 1.0, key=f"t_{i}")
            v = st.slider("Вязкость (сПз)", 0.001, 111.0, 15.0, 0.1, key=f"v_{i}")
            # Давление теперь None
            params.append({"p": None, "t": t, "v": v, "inj": None})
else:
    for i in range(NUM_ZONES):
        with st.sidebar.expander(f"Интервал {i+1}"):
            inj = st.slider("Приёмистость (м3/сут)", 0, 300, 150, 10, key=f"inj_{i}")
            params.append({"p": None, "t": None, "v": None, "inj": inj})

# --- ЛОГИКА РАСЧЕТА ---
zone_data = []
schedule_df = pd.DataFrame()
metrics_values = {"avg": 0}

if mode == "Добыча (Приток)":
    for i, d in enumerate(params):
        status = "Открыт"
        reason = "Нормальный режим"
        # Логика только по температуре и вязкости
        if d["t"] < 10.0 or d["v"] < 0.01:
            status = "Закрыт"
            reason = "Прорыв газа (Т < 10°C или Вязк < 0.01 сПз)"
        elif d["v"] < 2.0:
            status = "Закрыт"
            reason = "Прорыв воды (Вязк < 2.0 сПз)"
        zone_data.append({
            "Интервал": f"Зона {i+1}", 
            "Температура": d["t"], "Вязкость": d["v"], 
            "Статус": status, "Причина": reason
        })
else:
    # --- ЛОГИКА ЗАКАЧКИ ---
    inj_values = [d["inj"] for d in params]

    # 1. Исключаем нулевые значения из первичного расчета порога
    valid_inj = [q for q in inj_values if q > 0]
    initial_avg = sum(valid_inj) / len(valid_inj) if valid_inj else 0
    threshold = initial_avg * 1.3 if initial_avg > 0 else float('inf')

    active_indices = []
    for i, q in enumerate(inj_values):
        if q == 0:
            zone_data.append({
                "Интервал": f"Зона {i+1}", "Приёмистость": q, 
                "Статус": "Закрыт", "Причина": "Приемистость = 0 (заглушен)"
            })
        elif q > threshold:
            zone_data.append({
                "Интервал": f"Зона {i+1}", "Приёмистость": q, 
                "Статус": "Закрыт", "Причина": f"Прорыв закачки (>30% от средней {initial_avg:.0f} м3/сут)"
            })
        else:
            active_indices.append(i)
            zone_data.append({
                "Интервал": f"Зона {i+1}", "Приёмистость": q, 
                "Статус": "Открыт", "Причина": "Работает по графику оптимизации"
            })

    # 2. Пересчитываем среднюю ТОЛЬКО по ОТКРЫТЫМ интервалам для метрики
    open_inj_values = [inj_values[i] for i in active_indices]
    metrics_values["avg"] = round(sum(open_inj_values) / len(open_inj_values), 1) if open_inj_values else 0.0

    # --- ОПТИМИЗАЦИЯ РАСПИСАНИЯ ---
    table_rows = []
    
    if active_indices:
        active_qs = [inj_values[i] for i in active_indices]
        n = len(active_qs)
        joint_factor = 0.8
        qs_joint = [q * joint_factor for q in active_qs]

        S1 = sum(1/q for q in active_qs)
        S2 = sum(qj/q for qj, q in zip(qs_joint, active_qs))

        best_y = 0.0
        best_V = 0.0
        best_x = [0.0] * n

        for y in np.linspace(0, 24, 1000):
            V_cand = (24.0 + y * (S2 - 1.0)) / S1
            x_cand = [(V_cand - qs_joint[i] * y) / active_qs[i] for i in range(n)]
            
            if all(x >= -1e-3 for x in x_cand):
                if V_cand > best_V:
                    best_V = V_cand
                    best_y = y
                    best_x = x_cand

        for i in range(NUM_ZONES):
            if i in active_indices:
                idx = active_indices.index(i)
                h_solo = best_x[idx]
                h_joint = best_y
                h_total = h_solo + h_joint
                table_rows.append({
                    "Интервал": f"Интервал {i+1}",
                    "Соло-режим (ч)": h_solo,
                    "Совместный режим (ч)": h_joint,
                    "Итого (ч)": h_total,
                    "Статус": "Открыт"
                })
            else:
                table_rows.append({
                    "Интервал": f"Интервал {i+1}",
                    "Соло-режим (ч)": 0.0,
                    "Совместный режим (ч)": 0.0,
                    "Итого (ч)": 0.0,
                    "Статус": "Закрыт"
                })
    else:
        for i in range(NUM_ZONES):
            table_rows.append({
                "Интервал": f"Интервал {i+1}",
                "Соло-режим (ч)": 0.0, "Совместный режим (ч)": 0.0,
                "Итого (ч)": 0.0, "Статус": "Закрыт"
            })
            
    schedule_df = pd.DataFrame(table_rows)

# --- ВИЗУАЛИЗАЦИЯ СХЕМЫ ---
fig, ax = plt.subplots(figsize=(15, 6))
ax.set_xlim(0, NUM_ZONES * 2.8 + 0.5)
ax.set_ylim(0, 13)
ax.axis('off')

# Фон пласта
ax.fill_between([0.4, NUM_ZONES*2.8+0.1], 10.0, 12.5, color='#F0F4F8', alpha=0.7)
ax.text(0.5, 12.2, "Пласт / Коллектор", fontsize=11, color='#555555', style='italic')

# Ствол скважины
ax.plot([0.4, NUM_ZONES*2.8+0.1], [6.5, 6.5], color='#2C3E50', linewidth=6, zorder=1)
ax.plot([0.4, NUM_ZONES*2.8+0.1], [6.5, 6.5], color='#BDC3C7', linestyle='--', linewidth=1.5, zorder=2)

for i, data in enumerate(zone_data):
    x = i * 2.8 + 1.4
    y = 6.5
    
    color = "#27AE60" if data["Статус"] == "Открыт" else "#C0392B"
    
    circle = patches.Circle((x, y), radius=0.35, facecolor=color, edgecolor='black', linewidth=1.5, alpha=0.9, zorder=3)
    ax.add_patch(circle)
    ax.text(x, y, "ОТК" if data["Статус"]=="Открыт" else "ЗАК", ha='center', va='center', color='white', fontsize=8, fontweight='bold', zorder=4)
    
    if data["Статус"] == "Открыт":
        ax.arrow(x, 11.5, 0, -4.0, head_width=0.12, head_length=0.2, fc=color, ec=color, alpha=0.6, zorder=2)
        ax.arrow(x, 1.5, 0, 4.0, head_width=0.12, head_length=0.2, fc=color, ec=color, alpha=0.6, zorder=2)
        
    ax.text(x, 11.0, f"Зона {i+1}", ha='center', fontsize=10, fontweight='bold')
    
    reason_text = data["Причина"]
    if len(reason_text) > 28:
        reason_text = reason_text[:27] + "..."
    ax.text(x, 1.2, reason_text, ha='center', va='top', fontsize=7.5, color='#555555', fontweight='bold')

plt.tight_layout()

# --- ИНТЕРФЕЙС ---
st.subheader("Сводная таблица состояния")
df_status = pd.DataFrame(zone_data)
st.dataframe(df_status, hide_index=True, use_container_width=True)

col_plot, col_rec = st.columns([2, 1])
with col_plot:
    st.header("Схема горизонтального ствола")
    st.pyplot(fig)
with col_rec:
    st.header("Рекомендации системы")
    if mode == "Закачка (ППД)" and not schedule_df.empty:
        def color_status(val):
            if val == "Открыт": return 'background-color: #d4edda; color: #155724; font-weight: bold'
            elif val == "Закрыт": return 'background-color: #f8d7da; color: #721c24; font-weight: bold'
            return ''
            
        display_cols = ["Интервал", "Соло-режим (ч)", "Совместный режим (ч)", "Статус"]
        styled_df = schedule_df[display_cols].style.map(color_status, subset=['Статус']).format("{:.1f}", subset=["Соло-режим (ч)", "Совместный режим (ч)"])
        st.dataframe(styled_df, hide_index=True, use_container_width=True)
        
        st.divider()
        c1, _ = st.columns(2)
        c1.metric("Средняя приёмистость (активных)", f"{metrics_values['avg']} м3/сут")
        
    else:
        st.success("Контроль притока активен.")
        st.text("Пороги срабатывания:\n• Газ: Т < 10°C или Вязк < 0.01 сПз\n• Вода: Вязк < 2.0 сПз")

st.divider()
st.caption("MVP УКПЗ.")
