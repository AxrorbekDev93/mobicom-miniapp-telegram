import "../styles/ui.css";

export default function Navbar({tab, setTab}){
  return (
    <div className="navbar">
      <button className={"navBtn " + (tab==="home"?"active":"")} onClick={()=>setTab("home")}>
        <img src="/miniapp/ui/nav_home.png?v=1" alt="" />
      </button>
      <button className={"navBtn " + (tab==="catalog"?"active":"")} onClick={()=>setTab("catalog")}>
        <img src="/miniapp/ui/nav_catalog.png?v=1" alt="" />
      </button>
      <button className={"navBtn " + (tab==="loyalty"?"active":"")} onClick={()=>setTab("loyalty")}>
        <img src="/miniapp/ui/nav_loyalty.png?v=1" alt="" />
      </button>
      <button className={"navBtn " + (tab==="debt"?"active":"")} onClick={()=>setTab("debt")}>
        <img src="/miniapp/ui/nav_orders.png?v=1" alt="" />
      </button>
      <button className={"navBtn " + (tab==="debt"?"active":"")} onClick={()=>setTab("debt")}>
        <img src="/miniapp/ui/nav_debt.png?v=1" alt="" />
      </button>
    </div>
  );
}
