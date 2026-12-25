"""Daily technical score for the hosted dashboard, with no trading side effects."""
from src.screening.phase_indicators import classify_phase, calculate_relative_strength, detect_vcp_pattern
from src.screening.signal_engine import score_buy_signal


def screen(symbol, frame, spy):
    frame, spy = frame.sort_index(), spy.sort_index()
    if not frame.index.is_unique or not spy.index.is_unique:
        return None
    if len(frame)<205 or frame.index[-1]!=spy.index[-1]:
        return None
    price = float(frame.Close.iloc[-1])
    phase = classify_phase(frame,price)
    rs = calculate_relative_strength(frame.Close,spy.Close.reindex(frame.index))
    vcp = detect_vcp_pattern(frame,price,phase) if phase["phase"]==2 else None
    result = score_buy_signal(symbol,frame,price,phase,rs,None,vcp)
    return {"phase":int(phase["phase"]), "stage":str(phase["phase_name"]),
            "screen":float(result["score"]), "qualified":bool(result.get("is_buy",False))}
