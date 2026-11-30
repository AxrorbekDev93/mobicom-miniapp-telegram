import React from "react";

export default class ErrorBoundary extends React.Component {
  constructor(props){
    super(props);
    this.state = { hasError:false, error:null, info:null };
  }
  static getDerivedStateFromError(error){
    return { hasError:true, error };
  }
  componentDidCatch(error, info){
    this.setState({ info });
  }
  render(){
    if (this.state.hasError){
      const msg = String(this.state.error?.message || this.state.error || "Unknown error");
      return (
        <div style={{
          padding: 16,
          color: "white",
          background: "#0b0f14",
          minHeight: "100vh",
          fontFamily: "ui-sans-serif, system-ui"
        }}>
          <div style={{fontSize:18, fontWeight:900, marginBottom:10}}>MiniApp Crash</div>
          <div style={{whiteSpace:"pre-wrap", opacity:.9}}>{msg}</div>
          {this.state.info?.componentStack ? (
            <pre style={{marginTop:12, whiteSpace:"pre-wrap", opacity:.7}}>
              {this.state.info.componentStack}
            </pre>
          ) : null}
        </div>
      );
    }
    return this.props.children;
  }
}
