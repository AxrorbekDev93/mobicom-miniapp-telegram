import axios from "axios"
import { withTelegramId } from "./tgid";

// AUTO: API base (doesn't break relative URLs in prod)
axios.defaults.baseURL = import.meta.env.VITE_API_BASE || "";

export async function tmaAuth(){
  const tg = window.Telegram?.WebApp
  const initData = tg?.initData || ""

  console.log("TG:", !!window.Telegram, "WebApp:", !!tg, "initDataLen:", initData.length)

  if(!tg){
    return { status: "NO_TG_WEBAPP" }
  }

  try { tg.ready(); } catch(e) {}
  try { tg.expand(); } catch(e) {}

  if(!initData){
    console.log("initDataUnsafe:", tg.initDataUnsafe || {})
    return { status: "NO_INITDATA" }
  }

  try{
    const r = await axios.post("/api/tma/auth/", { initData })
    return r.data
  }catch(e){
    // IMPORTANT: show server response status
    const data = e?.response?.data
    if(data) return data
    return { status: "ERROR", detail: String(e?.message || e) }
  }
}