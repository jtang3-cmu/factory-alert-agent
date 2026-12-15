"""Build the Traditional Chinese project presentation from results.json."""

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
RESULTS = json.loads((ROOT / "outputs/results.json").read_text(encoding="utf-8"))
NAVY = RGBColor(12, 28, 45)
PANEL = RGBColor(23, 47, 67)
TEAL = RGBColor(25, 205, 188)
ORANGE = RGBColor(255, 181, 71)
RED = RGBColor(255, 111, 105)
WHITE = RGBColor(246, 249, 250)
MUTED = RGBColor(174, 194, 207)
FONT = "Noto Sans TC"

deck = Presentation()
deck.slide_width = Inches(13.333)
deck.slide_height = Inches(7.5)
blank = deck.slide_layouts[6]
outline = []
speaker_notes = []

story = [
    {
        "title": "Smart Factory Alert Agent",
        "subtitle": "從感測異常，到可執行的維護事件",
        "kind": "cover",
        "bullets": ["異常偵測", "事件彙整", "SOP 建議與工單"],
        "notes": "開場先用一句話定位：這是一個把原始感測訊號轉成維護人員可處理事件的端到端原型。接下來依序說明它面對的偵測難題、設計取捨、實際結果與目前限制。",
        "figure": None,
    },
    {
        "title": "真正的難題：越界不等於異常全貌",
        "kind": "challenge",
        "bullets": [
            "硬門檻容易解釋，卻看不到門檻內的緩慢漂移或多感測器變化",
            "逐列告警會切碎事件，維護人員難以掌握故障脈絡",
            f"本次資料包含 {len(RESULTS['data']['fault_counts'])} 類故障；其中 {len(RESULTS['data']['fault_group_types']['threshold_blind'])} 類刻意落在門檻盲區",
        ],
        "notes": "先從問題而非模型開始。題目門檻能可靠指出明確越界，但有些訊號在單點上正常、合在時間序列或多個感測器後才異常。第二個問題是把逐列訊號整理成事件，讓告警可以被追蹤和處置。",
        "figure": None,
    },
    {
        "title": "一條可追溯的資料到處置流程",
        "kind": "architecture",
        "bullets": [
            "前處理與特徵只使用當下及過去資料",
            "題目門檻與 Isolation Forest 分工評分，再融合成告警",
            "Agent 查工具與 SOP，產生建議、事件和工單",
        ],
        "notes": "沿著流程由左到右講解。標籤只用於評估；Scaler 與 Isolation Forest 只在 baseline fit。偵測器決定分數和 BREACH/PATTERN，Agent 與建議模型沒有權限改寫告警。",
        "figure": None,
    },
    {
        "title": "資料規模與前處理品質",
        "kind": "data",
        "bullets": [
            f"{RESULTS['data']['n_rows']} 筆感測資料，{RESULTS['data']['n_abnormal']} 筆異常列，涵蓋 {len(RESULTS['data']['fault_counts'])} 類故障",
            f"{RESULTS['data']['missing_cells']} 個缺值與 {RESULTS['data']['error_codes']} 個錯誤碼；以前向補值處理 {RESULTS['data']['filled_by_ffill']} 格",
            f"{RESULTS['data']['unscorable']} 列無法評分；門檻可見 {RESULTS['data']['group_counts']['threshold_visible']} 列、門檻盲區 {RESULTS['data']['group_counts']['threshold_blind']} 列",
        ],
        "notes": "這是可重現的合成資料，不是現場抽樣。前向補值符合因果限制；無法可靠計分的列會保留為未評分。門檻可見和盲區兩組用來檢查 ML 是否補上門檻能力不足之處。",
        "figure": "outputs/figures/timeseries.png",
    },
    {
        "title": "融合偵測：保留可解釋性，補上模式能力",
        "kind": "metrics",
        "bullets": [
            "題目門檻：高 precision、低 recall，幾乎沒有誤報",
            "Isolation Forest：能找到門檻內模式，但單獨使用仍有漏報",
            f"融合 F1 {RESULTS['metrics']['row_level']['fused']['f1']:.3f}；門檻 / IF 分別為 {RESULTS['metrics']['row_level']['threshold']['f1']:.3f} / {RESULTS['metrics']['row_level']['iforest']['f1']:.3f}",
        ],
        "notes": f"用圖形比較三種方法的 F1，再補充完整 precision、recall 和 FPR。融合結果 precision {RESULTS['metrics']['row_level']['fused']['precision']:.3f}、recall {RESULTS['metrics']['row_level']['fused']['recall']:.3f}、FPR {RESULTS['metrics']['row_level']['fused']['fpr']:.3f}。這是本次固定資料集上的評估，不代表已達成產線 SLA。",
        "figure": None,
    },
    {
        "title": "不只看列分數：事件命中與故障差異",
        "kind": "events",
        "bullets": [
            f"偵測到 {RESULTS['metrics']['event_level']['events_total']} 個事件中的 {RESULTS['metrics']['event_level']['events_detected']} 個；平均延遲 {RESULTS['metrics']['event_level']['mean_delay_rows']:.1f} 列",
            f"門檻盲區 recall：門檻 {RESULTS['metrics']['per_group']['threshold_blind']['threshold']['recall']:.3f}，融合 {RESULTS['metrics']['per_group']['threshold_blind']['fused']['recall']:.3f}",
            f"各故障差異明顯：sensor_stuck recall 為 {RESULTS['metrics']['per_fault']['sensor_stuck']['recall']:.2f}，其他類別不一",
            f"{len(RESULTS['metrics']['robustness']['seeds'])} 個 seed 的 F1 平均 {RESULTS['metrics']['robustness']['f1_mean']:.3f}，標準差 {RESULTS['metrics']['robustness']['f1_std']:.3f}",
        ],
        "notes": "此頁先講事件指標，再看每類故障的 recall。門檻盲區的門檻 recall 為零是資料設計使然；sensor_stuck 是目前明確的弱項。多 seed 結果提供穩健度參考，但不能取代更豐富的現場資料驗證。",
        "figure": None,
    },
    {
        "title": "從訊號到工單：Agent 的責任邊界",
        "kind": "agent",
        "bullets": [
            f"{RESULTS['agent']['n_incidents']} 個 incident 彙整為 {RESULTS['agent']['n_tickets']} 張工單",
            "工具依固定流程取得感測器資訊並搜尋 SOP",
            "建議可用模板或本機 Ollama；SOP 引用受清單限制",
            "fault_hint 只供事後建議，不影響告警判定",
        ],
        "notes": "強調 Agent 的價值是把告警轉成交接資料和處置建議。它不是讓 LLM 決定設備是否異常；即使 advisor 失敗，仍回退到模板。",
        "figure": None,
    },
    {
        "title": "Demo：可操作的故障注入測試站",
        "kind": "demo",
        "bullets": [
            "選擇故障訊號、修改讀值，再逐筆或即時播放",
            "每筆資料走同一套 OnlineDetector 與 SOP 建議流程",
            "故障模式只設定輸入，不會強迫系統發出告警",
        ],
        "notes": "展示測試站畫面，說明如何選擇模式、調整訊號並逐筆送入。若現場演示，建議事先啟動 python scripts/run_demo_server.py。畫面是本機測試站，不連接真實設備。",
        "figure": "outputs/figures/demo_screenshot.png",
    },
    {
        "title": "品質驗證：一致性、測試與延遲",
        "kind": "quality",
        "bullets": [
            f"{RESULTS['tests']['passed']} 項測試全數通過，覆蓋率 {RESULTS['tests']['coverage_percent']:.2f}%",
            "批次與逐列串流結果一致",
            f"逐列延遲 p50 {RESULTS['stream']['per_row_ms_p50']:.2f} ms、p95 {RESULTS['stream']['per_row_ms_p95']:.2f} ms（不含 LLM）",
        ],
        "notes": "這些結果顯示目前程式路徑有基本測試與串流一致性保障。延遲是本機測量，不含 LLM，不能視為部署環境的服務承諾。",
        "figure": None,
    },
    {
        "title": "AI 工具怎麼用：產生草稿，人做判斷",
        "kind": "ai",
        "bullets": [
            "Codex：規格拆解、程式實作、測試與報告整理",
            "Claude / Claude Code：規格討論與交叉審查",
            "Ollama + Qwen2.5:7b：本機 advisor prompt 比較",
            f"紀錄 {RESULTS['ai_usage']['entries']} 筆、涵蓋 {len(RESULTS['ai_usage']['by_stage'])} 個階段；分鐘與免費方案截圖未留存",
            "兩輪 review 留有發現與追蹤，最終決策由人工確認",
        ],
        "notes": "明確說明工具的用途與限制。記錄中的實際使用分鐘為空，免費方案佐證也沒有截圖，所以不宣稱節省了多少時間或已完成方案驗證。prompt 比較有自動 schema/SOP 檢核紀錄，人工評分仍待補。",
        "figure": None,
    },
    {
        "title": "目前限制與落地前工作",
        "kind": "roadmap",
        "bullets": [
            "合成資料與故障比例不代表真實產線分布",
            "sensor_stuck 是目前需優先改善的故障類別",
            "以現場歷史資料重新校準，並測試漂移、斷線與缺值",
            "先以影子模式觀察，再串接 MQTT/OPC-UA 與 MES",
        ],
        "notes": "把結果限制轉成落地順序：先取得現場資料、校準與監控，再做影子部署，最後才串接正式告警與維修工單。",
        "figure": None,
    },
    {
        "title": "重點回顧｜程式、報告與 Demo",
        "kind": "closing",
        "bullets": [
            f"融合偵測兼顧硬門檻與門檻內模式，F1 為 {RESULTS['metrics']['row_level']['fused']['f1']:.3f}",
            "事件流程把分數接到 SOP 建議與工單",
            "公開 repository 含程式碼、測試站、圖表與技術報告",
            "GitHub：github.com/jtang3-cmu/factory-alert-agent",
        ],
        "notes": "用融合模型 F1 和端到端流程兩點總結，然後提供 repository，方便查看程式、測試、demo 與報告。最後留時間回答問題。",
        "figure": None,
    },
]

for index, item in enumerate(story, start=1):
    slide = deck.slides.add_slide(blank)
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = NAVY
    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.13), deck.slide_height)
    accent.fill.solid()
    accent.fill.fore_color.rgb = TEAL
    accent.line.fill.background()

    title_box = slide.shapes.add_textbox(Inches(0.65), Inches(0.4), Inches(12.0), Inches(0.65))
    title_frame = title_box.text_frame
    title_frame.clear()
    title = title_frame.paragraphs[0]
    title.text = item["title"]
    title.font.name = FONT
    title.font.size = Pt(27)
    title.font.bold = True
    title.font.color.rgb = WHITE

    eyebrow = slide.shapes.add_textbox(Inches(0.68), Inches(1.12), Inches(11.8), Inches(0.3))
    eyebrow_p = eyebrow.text_frame.paragraphs[0]
    eyebrow_p.text = f"SMART FACTORY ALERT AGENT     /     {index:02d}"
    eyebrow_p.font.name = FONT
    eyebrow_p.font.size = Pt(9)
    eyebrow_p.font.color.rgb = TEAL

    kind = item["kind"]
    if kind == "cover":
        sub = slide.shapes.add_textbox(Inches(0.8), Inches(2.1), Inches(7.2), Inches(1.1))
        p = sub.text_frame.paragraphs[0]
        p.text = item["subtitle"]
        p.font.name = FONT
        p.font.size = Pt(30)
        p.font.bold = True
        p.font.color.rgb = WHITE
        stats = [
            f"{RESULTS['data']['n_rows']} 筆感測資料",
            f"{RESULTS['metrics']['event_level']['events_detected']} / {RESULTS['metrics']['event_level']['events_total']} 事件命中",
            f"{RESULTS['metrics']['row_level']['fused']['f1']:.3f} 融合 F1",
        ]
        for j, stat in enumerate(stats):
            card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8 + j * 2.35), Inches(4.05), Inches(2.1), Inches(0.8))
            card.fill.solid(); card.fill.fore_color.rgb = PANEL; card.line.color.rgb = PANEL
            p = card.text_frame.paragraphs[0]; p.text = stat; p.font.name = FONT; p.font.size = Pt(15); p.font.bold = True; p.font.color.rgb = TEAL; p.alignment = PP_ALIGN.CENTER
            card.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        # A small native sensor motif gives the title slide its own visual identity.
        for j, height in enumerate([1.0, 1.55, 0.8, 2.0, 1.25, 2.3, 1.6]):
            bar = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(9.15 + j * 0.42), Inches(5.1 - height), Inches(0.2), Inches(height))
            bar.fill.solid(); bar.fill.fore_color.rgb = TEAL if j in (2, 5) else RGBColor(54, 99, 120); bar.line.fill.background()
        bullet_start_y = 5.55
        for j, text in enumerate(item["bullets"]):
            box = slide.shapes.add_textbox(Inches(0.85 + j * 2.45), Inches(bullet_start_y), Inches(2.3), Inches(0.45))
            p = box.text_frame.paragraphs[0]; p.text = text; p.font.name = FONT; p.font.size = Pt(13); p.font.color.rgb = MUTED; p.alignment = PP_ALIGN.CENTER
    elif kind == "challenge":
        challenge_cards = [
            ("題目門檻", "容易說明已知越界", TEAL),
            ("模式異常", "單點正常，時間或多感測器組合異常", ORANGE),
            ("事件處置", "連續訊號要彙整成可追蹤工作", RGBColor(135,171,255)),
        ]
        for j, (label, desc, color) in enumerate(challenge_cards):
            x = .72 + j * 4.18
            shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(2.1), Inches(3.7), Inches(1.6))
            shape.fill.solid(); shape.fill.fore_color.rgb = PANEL; shape.line.color.rgb = color
            p = shape.text_frame.paragraphs[0]; p.text = label; p.font.name = FONT; p.font.size = Pt(20); p.font.bold = True; p.font.color.rgb = color; p.alignment = PP_ALIGN.CENTER
            p = shape.text_frame.add_paragraph(); p.text = desc; p.font.name = FONT; p.font.size = Pt(13); p.font.color.rgb = WHITE; p.alignment = PP_ALIGN.CENTER
            shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        groups = RESULTS["data"]["fault_group_types"]
        line = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.05), Inches(4.35), Inches(11.2), Inches(.9))
        line.fill.solid(); line.fill.fore_color.rgb = RGBColor(55,48,35); line.line.color.rgb = ORANGE
        p = line.text_frame.paragraphs[0]
        p.text = f"測試設計：{len(RESULTS['data']['fault_counts'])} 類故障情境，其中 {len(groups['threshold_blind'])} 類屬於門檻盲區"
        p.font.name = FONT; p.font.size = Pt(18); p.font.bold = True; p.font.color.rgb = WHITE; p.alignment = PP_ALIGN.CENTER
        line.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    elif kind == "architecture":
        labels = ["感測資料", "因果前處理", "門檻 + IF", "事件彙整", "Agent / SOP", "工單與報告"]
        x0 = 0.62
        for j, label in enumerate(labels):
            x = x0 + j * 2.08
            box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(2.55), Inches(1.65), Inches(1.0))
            box.fill.solid(); box.fill.fore_color.rgb = PANEL if j not in (2, 4) else RGBColor(25, 74, 83); box.line.color.rgb = TEAL if j in (2, 4) else RGBColor(59, 91, 111)
            p = box.text_frame.paragraphs[0]; p.text = label; p.font.name = FONT; p.font.size = Pt(14); p.font.bold = True; p.font.color.rgb = WHITE; p.alignment = PP_ALIGN.CENTER
            box.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            if j < len(labels) - 1:
                conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x + 1.67), Inches(3.05), Inches(x + 2.02), Inches(3.05))
                conn.line.color.rgb = TEAL; conn.line.width = Pt(2)
        mini = ["只看當下與過去", "Baseline fit", "BREACH / PATTERN", "合併連續告警", "LLM 不改分數", "可追蹤輸出"]
        for j, label in enumerate(mini):
            box = slide.shapes.add_textbox(Inches(x0 + j * 2.08 - 0.04), Inches(3.72), Inches(1.75), Inches(0.55))
            p=box.text_frame.paragraphs[0]; p.text=label; p.font.name=FONT; p.font.size=Pt(10); p.font.color.rgb=MUTED; p.alignment=PP_ALIGN.CENTER
    elif kind == "data":
        chart = ROOT / item["figure"]
        slide.shapes.add_picture(str(chart), Inches(.72), Inches(1.65), width=Inches(6.0), height=Inches(4.5))
        facts = [
            ("資料列", f"{RESULTS['data']['n_rows']}"),
            ("異常列", f"{RESULTS['data']['n_abnormal']}"),
            ("未評分", f"{RESULTS['data']['unscorable']}"),
        ]
        for j, (label, value) in enumerate(facts):
            y = 1.8 + j * 1.18
            shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.35), Inches(y), Inches(4.5), Inches(.9))
            shape.fill.solid(); shape.fill.fore_color.rgb = PANEL; shape.line.color.rgb = RGBColor(57,91,108)
            p = shape.text_frame.paragraphs[0]; p.text = value; p.font.name = FONT; p.font.size = Pt(23); p.font.bold = True; p.font.color.rgb = TEAL; p.alignment = PP_ALIGN.CENTER
            p = shape.text_frame.add_paragraph(); p.text = label; p.font.name = FONT; p.font.size = Pt(11); p.font.color.rgb = MUTED; p.alignment = PP_ALIGN.CENTER
            shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        quality = slide.shapes.add_textbox(Inches(.9), Inches(5.85), Inches(11.6), Inches(.5))
        p=quality.text_frame.paragraphs[0]; p.text=f"門檻可見 {RESULTS['data']['group_counts']['threshold_visible']} 列    •    門檻盲區 {RESULTS['data']['group_counts']['threshold_blind']} 列    •    前向補值 {RESULTS['data']['filled_by_ffill']} 格"; p.font.name=FONT; p.font.size=Pt(16); p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
    elif kind == "metrics":
        values = [RESULTS["metrics"]["row_level"][key]["f1"] for key in ("threshold", "iforest", "fused")]
        labels = ["題目門檻", "Isolation Forest", "融合"]
        for j, (label, value) in enumerate(zip(labels, values)):
            y = 2.05 + j * 1.15
            tx = slide.shapes.add_textbox(Inches(0.85), Inches(y), Inches(2.2), Inches(0.42)); p=tx.text_frame.paragraphs[0]; p.text=label; p.font.name=FONT; p.font.size=Pt(15); p.font.color.rgb=WHITE
            bg = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(3.0), Inches(y), Inches(6.1), Inches(0.48)); bg.fill.solid(); bg.fill.fore_color.rgb=PANEL; bg.line.fill.background()
            bar = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(3.0), Inches(y), Inches(6.1 * value), Inches(0.48)); bar.fill.solid(); bar.fill.fore_color.rgb=TEAL if j==2 else RGBColor(70,132,147); bar.line.fill.background()
            tx = slide.shapes.add_textbox(Inches(9.35), Inches(y - 0.02), Inches(1.0), Inches(0.48)); p=tx.text_frame.paragraphs[0]; p.text=f"{value:.3f}"; p.font.name=FONT; p.font.size=Pt(19); p.font.bold=True; p.font.color.rgb=TEAL
        for j, key in enumerate(("threshold", "iforest", "fused")):
            metric=RESULTS["metrics"]["row_level"][key]
            text=f"P {metric['precision']:.3f}    R {metric['recall']:.3f}    FPR {metric['fpr']:.3f}"
            tx=slide.shapes.add_textbox(Inches(10.15), Inches(2.0+j*1.15), Inches(2.55), Inches(0.55)); p=tx.text_frame.paragraphs[0]; p.text=text; p.font.name=FONT; p.font.size=Pt(11); p.font.color.rgb=MUTED
        foot=slide.shapes.add_textbox(Inches(0.9), Inches(5.9), Inches(11.6), Inches(0.6)); p=foot.text_frame.paragraphs[0]; p.text="融合把門檻的明確性與模型的模式偵測結合；仍須同時追蹤誤報成本。"; p.font.name=FONT; p.font.size=Pt(16); p.font.color.rgb=WHITE
    elif kind == "events":
        metric=RESULTS["metrics"]["event_level"]
        hit=slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.9), Inches(2.0), Inches(2.4), Inches(2.4)); hit.fill.solid(); hit.fill.fore_color.rgb=RGBColor(25,74,83); hit.line.color.rgb=TEAL; hit.line.width=Pt(3)
        p=hit.text_frame.paragraphs[0]; p.text=f"{metric['events_detected']} / {metric['events_total']}"; p.font.name=FONT; p.font.size=Pt(31); p.font.bold=True; p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER; hit.text_frame.vertical_anchor=MSO_ANCHOR.MIDDLE
        lab=slide.shapes.add_textbox(Inches(0.9), Inches(4.55), Inches(2.4), Inches(0.5)); p=lab.text_frame.paragraphs[0]; p.text="事件成功偵測"; p.font.name=FONT; p.font.size=Pt(15); p.font.color.rgb=TEAL; p.alignment=PP_ALIGN.CENTER
        faults=RESULTS["metrics"]["per_fault"]
        for j,(name,values) in enumerate(faults.items()):
            col=j%3; row=j//3; x=4.0+col*2.85; y=2.05+row*1.75
            label=slide.shapes.add_textbox(Inches(x), Inches(y), Inches(2.55), Inches(.35)); p=label.text_frame.paragraphs[0]; p.text=name.replace('_',' '); p.font.name=FONT; p.font.size=Pt(13); p.font.color.rgb=WHITE
            bar=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y+.48), Inches(2.0*values['recall']), Inches(.24)); bar.fill.solid(); bar.fill.fore_color.rgb=RED if values['recall']==0 else TEAL; bar.line.fill.background()
            val=slide.shapes.add_textbox(Inches(x+2.08), Inches(y+.37), Inches(.55), Inches(.4)); p=val.text_frame.paragraphs[0]; p.text=f"{values['recall']:.2f}"; p.font.name=FONT; p.font.size=Pt(13); p.font.color.rgb=WHITE
        robust=RESULTS["metrics"]["robustness"]
        tx=slide.shapes.add_textbox(Inches(4), Inches(5.8), Inches(8.3), Inches(.5)); p=tx.text_frame.paragraphs[0]; p.text=f"多 seed F1：平均 {robust['f1_mean']:.3f}，標準差 {robust['f1_std']:.3f}     •     sensor_stuck 是待改善項目"; p.font.name=FONT; p.font.size=Pt(14); p.font.color.rgb=MUTED
    elif kind == "agent":
        stages=[("偵測器", "分數與告警類型"),("工具", "讀值 / 統計 / SOP"),("Advisor", "模板或本機模型"),("交接", "Incident / Ticket")]
        for j,(name,desc) in enumerate(stages):
            x=.9+j*3.05
            shape=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(2.35), Inches(2.35), Inches(1.5)); shape.fill.solid(); shape.fill.fore_color.rgb=PANEL; shape.line.color.rgb=TEAL
            p=shape.text_frame.paragraphs[0]; p.text=name; p.font.name=FONT; p.font.size=Pt(19); p.font.bold=True; p.font.color.rgb=TEAL; p.alignment=PP_ALIGN.CENTER
            p=shape.text_frame.add_paragraph(); p.text=desc; p.font.name=FONT; p.font.size=Pt(12); p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
            shape.text_frame.vertical_anchor=MSO_ANCHOR.MIDDLE
            if j<3:
                c=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x+2.38), Inches(3.1), Inches(x+2.94), Inches(3.1)); c.line.color.rgb=TEAL; c.line.width=Pt(2)
        count=slide.shapes.add_textbox(Inches(1.0), Inches(4.65), Inches(11.0), Inches(.75)); p=count.text_frame.paragraphs[0]; p.text=f"{RESULTS['agent']['n_incidents']} 個事件   →   {RESULTS['agent']['n_tickets']} 張工單"; p.font.name=FONT; p.font.size=Pt(25); p.font.bold=True; p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
    elif kind == "demo":
        image=ROOT/item["figure"]
        slide.shapes.add_picture(str(image), Inches(.72), Inches(1.65), width=Inches(6.0), height=Inches(4.5))
        for j, text in enumerate(item["bullets"]):
            box=slide.shapes.add_textbox(Inches(7.15), Inches(1.85+j*1.25), Inches(5.2), Inches(.95)); p=box.text_frame.paragraphs[0]; p.text=text; p.font.name=FONT; p.font.size=Pt(16); p.font.color.rgb=WHITE
    elif kind == "quality":
        vals=[("測試",f"{RESULTS['tests']['passed']} / {RESULTS['tests']['total']}"),("覆蓋率",f"{RESULTS['tests']['coverage_percent']:.2f}%"),("串流一致",str(RESULTS['stream']['equivalent_to_batch'])),("p95 延遲",f"{RESULTS['stream']['per_row_ms_p95']:.2f} ms")]
        for j,(label,value) in enumerate(vals):
            x=.85+j*3.08; shape=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(2.35), Inches(2.7), Inches(1.65)); shape.fill.solid(); shape.fill.fore_color.rgb=PANEL; shape.line.color.rgb=RGBColor(57,91,108)
            p=shape.text_frame.paragraphs[0]; p.text=value; p.font.name=FONT; p.font.size=Pt(24); p.font.bold=True; p.font.color.rgb=TEAL; p.alignment=PP_ALIGN.CENTER
            p=shape.text_frame.add_paragraph(); p.text=label; p.font.name=FONT; p.font.size=Pt(13); p.font.color.rgb=MUTED; p.alignment=PP_ALIGN.CENTER
            shape.text_frame.vertical_anchor=MSO_ANCHOR.MIDDLE
        foot=slide.shapes.add_textbox(Inches(1), Inches(4.65), Inches(11), Inches(.55)); p=foot.text_frame.paragraphs[0]; p.text="本機量測，不含 LLM 呼叫；上線環境仍需重新壓測。"; p.font.name=FONT; p.font.size=Pt(15); p.font.color.rgb=MUTED; p.alignment=PP_ALIGN.CENTER
    elif kind == "ai":
        cards=[("Codex", "拆規格、實作、測試、整理報告", TEAL),("Claude", "討論方案與交叉審查", ORANGE),("Ollama", "本機 Qwen2.5:7b prompt 比較", RGBColor(135,171,255))]
        for j,(name,desc,color) in enumerate(cards):
            x=.82+j*4.08; shape=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(1.95), Inches(3.55), Inches(1.35)); shape.fill.solid(); shape.fill.fore_color.rgb=PANEL; shape.line.color.rgb=color
            p=shape.text_frame.paragraphs[0]; p.text=name; p.font.name=FONT; p.font.size=Pt(20); p.font.bold=True; p.font.color.rgb=color; p.alignment=PP_ALIGN.CENTER
            p=shape.text_frame.add_paragraph(); p.text=desc; p.font.name=FONT; p.font.size=Pt(12); p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
        ai=RESULTS["ai_usage"]
        note=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(.9), Inches(4.0), Inches(11.45), Inches(1.2)); note.fill.solid(); note.fill.fore_color.rgb=RGBColor(55,48,35); note.line.color.rgb=ORANGE
        p=note.text_frame.paragraphs[0]; p.text=f"{ai['entries']} 筆紀錄   •   {len(ai['by_stage'])} 個階段   •   Review {ai['code_review']['round1_issues']} 項發現 / {ai['code_review']['round1_fixed']} 項修正"; p.font.name=FONT; p.font.size=Pt(16); p.font.bold=True; p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
        p=note.text_frame.add_paragraph(); p.text="未記錄實際分鐘，也沒有免費方案截圖；不估算節省或宣稱方案已核實。"; p.font.name=FONT; p.font.size=Pt(13); p.font.color.rgb=ORANGE; p.alignment=PP_ALIGN.CENTER
    elif kind == "roadmap":
        steps=[("現在", "合成資料驗證"),("下一步", "現場資料校準"),("試行", "影子模式與漂移監控"),("整合", "設備通訊與 MES")]
        for j,(label,desc) in enumerate(steps):
            x=.85+j*3.08; dot=slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x+.72), Inches(2.25), Inches(.8), Inches(.8)); dot.fill.solid(); dot.fill.fore_color.rgb=TEAL if j==0 else PANEL; dot.line.color.rgb=TEAL
            p=dot.text_frame.paragraphs[0]; p.text=str(j+1); p.font.size=Pt(19); p.font.bold=True; p.font.color.rgb=NAVY if j==0 else TEAL; p.alignment=PP_ALIGN.CENTER; dot.text_frame.vertical_anchor=MSO_ANCHOR.MIDDLE
            box=slide.shapes.add_textbox(Inches(x), Inches(3.25), Inches(2.3), Inches(.85)); p=box.text_frame.paragraphs[0]; p.text=label; p.font.name=FONT; p.font.size=Pt(16); p.font.bold=True; p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
            p=box.text_frame.add_paragraph(); p.text=desc; p.font.name=FONT; p.font.size=Pt(12); p.font.color.rgb=MUTED; p.alignment=PP_ALIGN.CENTER
            if j<3:
                line=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x+1.58), Inches(2.65), Inches(x+3.0), Inches(2.65)); line.line.color.rgb=TEAL; line.line.width=Pt(2)
    elif kind == "closing":
        title=slide.shapes.add_textbox(Inches(.9), Inches(2.0), Inches(11.4), Inches(.8)); p=title.text_frame.paragraphs[0]; p.text="由可解釋告警，走向可追蹤處置"; p.font.name=FONT; p.font.size=Pt(30); p.font.bold=True; p.font.color.rgb=WHITE; p.alignment=PP_ALIGN.CENTER
        repo=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(2.25), Inches(3.45), Inches(8.85), Inches(1.0)); repo.fill.solid(); repo.fill.fore_color.rgb=PANEL; repo.line.color.rgb=TEAL
        p=repo.text_frame.paragraphs[0]; p.text="github.com/jtang3-cmu/factory-alert-agent"; p.font.name=FONT; p.font.size=Pt(21); p.font.color.rgb=TEAL; p.alignment=PP_ALIGN.CENTER; repo.text_frame.vertical_anchor=MSO_ANCHOR.MIDDLE
        repo.click_action.hyperlink.address="https://github.com/jtang3-cmu/factory-alert-agent"

    if kind == "challenge":
        y=5.65
        for text in item["bullets"]:
            box=slide.shapes.add_textbox(Inches(.82), Inches(y), Inches(11.8), Inches(.42)); p=box.text_frame.paragraphs[0]; p.text="•  "+text; p.font.name=FONT; p.font.size=Pt(13); p.font.color.rgb=MUTED; y += .38

    footer=slide.shapes.add_textbox(Inches(.68), Inches(7.05), Inches(11.8), Inches(.2))
    p=footer.text_frame.paragraphs[0]; p.text="Smart Factory Alert Agent   •   數據來源：outputs/results.json"; p.font.name=FONT; p.font.size=Pt(8); p.font.color.rgb=MUTED

    outline.extend([f"# {item['title']}", ""])
    outline.extend(f"- {bullet}" for bullet in item["bullets"])
    if item.get("figure"):
        outline.extend(["", f"![{item['title']}]({item['figure']})"])
    outline.extend(["", f"講者備註：{item['notes']}", "", "---", ""])
    speaker_notes.extend([f"## {index:02d}. {item['title']}", "", item["notes"], ""])

source_keys_by_kind = {
    "cover": ["meta.version", "meta.seed", "data.n_rows", "metrics.row_level.fused.f1"],
    "challenge": ["data.fault_counts", "data.fault_group_types.threshold_blind"],
    "architecture": ["model.n_estimators", "model.alert_threshold"],
    "data": ["data.n_rows", "data.n_abnormal", "data.unscorable", "data.group_counts"],
    "metrics": ["metrics.row_level"],
    "events": ["metrics.event_level", "metrics.per_fault", "metrics.robustness"],
    "agent": ["agent.n_incidents", "agent.n_tickets"],
    "demo": ["stream.equivalent_to_batch"],
    "quality": ["tests.passed", "tests.coverage_percent", "stream"],
    "ai": ["ai_usage.entries", "ai_usage.by_stage", "ai_usage.code_review"],
    "roadmap": ["data.n_rows", "metrics.per_fault.sensor_stuck"],
    "closing": ["metrics.row_level.fused.f1", "metrics.event_level.detection_rate"],
}
slides_input = {
    "deck": {
        "title": "Smart Factory Alert Agent",
        "subtitle": "從感測異常，到可執行的維護事件",
        "language": "zh-TW",
        "duration_min": 15,
        "slide_count": len(story),
    },
    "slides": [
        {
            "id": f"s{index:02d}",
            "title": item["title"],
            "bullets": item["bullets"],
            "figure": item["figure"],
            "speaker_notes": item["notes"],
            "source_keys": source_keys_by_kind[item["kind"]],
        }
        for index, item in enumerate(story, start=1)
    ],
}
(ROOT / "outputs/slides_input.json").write_text(
    json.dumps(slides_input, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

deliverables = ROOT / "deliverables"
deliverables.mkdir(exist_ok=True)
deck.save(deliverables / "15_minute_presentation.pptx")
(ROOT / "outputs/slides_outline.md").write_text("\n".join(outline), encoding="utf-8")
(deliverables / "15_minute_speaker_notes.md").write_text(
    "# 15 分鐘簡報講稿\n\n"
    "簡報採 12 頁敘事：問題 → 資料 → 設計 → 結果 → Demo → AI 工作流 → 落地。"
    "不在投影片標示逐頁時間。量化結果取自 `outputs/results.json`。\n\n"
    + "\n".join(speaker_notes)
    + "\n## GitHub 原始碼與畫面\n\n"
    + "- 專案：[factory-alert-agent](https://github.com/jtang3-cmu/factory-alert-agent)\n"
    + "- 偵測與 Agent 程式：[src/factory_agent](https://github.com/jtang3-cmu/factory-alert-agent/tree/main/src/factory_agent)\n"
    + "- 簡報產生器：[build_presentation.py](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/deliverables/build_presentation.py)\n"
    + "- Demo 說明：[demo/README.md](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/demo/README.md)\n"
    + "- Demo 截圖：[demo_screenshot.png](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/outputs/figures/demo_screenshot.png)\n"
    + "- 技術報告：[outputs/report.md](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/outputs/report.md)\n"
    + "- AI 使用紀錄：[docs/ai_usage_log.csv](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/docs/ai_usage_log.csv)\n"
    + "\nGitHub 網頁只會顯示已推送的版本。\n",
    encoding="utf-8",
)
