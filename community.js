import { createClient } from "https://esm.sh/@supabase/supabase-js@2.89.0";
const supabase = createClient("https://pqnhvltjmtibeqkxsvhx.supabase.co", "sb_publishable_tdO7khJ6QxIiYpH4Rnx0Bg_wTTFOx66");
const game = location.pathname.startsWith("/wwm") ? "wwm" : "oh";
const $ = id => document.getElementById(id);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let currentUser = null;\nlet pendingEmail = "";
function message(s, bad=false){$("community-message").textContent=s;$("community-message").style.color=bad?"#ff9b9b":"#9fe8c1";}
function code(){return $("community-code").value;}
async function refresh(){
 const result=await supabase.auth.getUser(); currentUser=result.data.user;
 $("community-auth").hidden=!!currentUser;$("community-user").hidden=!currentUser;
 $("community-user").textContent=currentUser?"Signed in: "+(currentUser.email||currentUser.phone||"ZYTKAVERSE member"):"";
 $("community-actions").hidden=!currentUser;await load();
}
async function load(){
 const c=code();if(!c)return;
 const results=await Promise.all([
  supabase.from("code_feedback").select("status").eq("game",game).ilike("code",c),
  supabase.from("comments").select("id,body,created_at,user_id").eq("game",game).ilike("code",c).is("deleted_at",null).order("created_at",{ascending:false}).limit(50)
 ]);
 const feedback=results[0],comments=results[1];
 if(feedback.error||comments.error){message("Could not load community data. Check Data API grants and RLS.",true);return;}
 const labels=[["working","Working"],["not_working","Not working"],["expired","Expired"],["already_redeemed","Already redeemed"]];
 $("feedback-summary").innerHTML=labels.map(([k,l])=>'<span class="community-count">'+l+': <b>'+feedback.data.filter(x=>x.status===k).length+'</b></span>').join("");
 if(!comments.data.length){$("community-comments").innerHTML='<p class="community-muted">No comments yet. Be the first to share useful information.</p>';return;}
 const ids=[...new Set(comments.data.map(x=>x.user_id))];
 const p=await supabase.from("profiles").select("id,username,display_name").in("id",ids);
 const names=new Map((p.data||[]).map(x=>[x.id,x.username||x.display_name||"Member"]));
 $("community-comments").innerHTML=comments.data.map(x=>'<article class="community-comment"><b>'+esc(names.get(x.user_id)||"Member")+'</b><small>'+new Date(x.created_at).toLocaleString()+'</small><p>'+esc(x.body)+'</p></article>').join("");
}
async function emailLogin(){
 const email=$("community-email").value.trim();if(!email)return message("Enter your email address first.",true);
 const r=await supabase.auth.signInWithOtp({email});
 if(r.error)return message(r.error.message,true);
 pendingEmail=email;$("community-token").hidden=false;$("community-email-verify").hidden=false;$("community-token").focus();
 message("An 8-digit verification code was sent. Check your email inbox.");
}
async function verifyEmailCode(){
 const token=$("community-token").value.trim();
 if(!pendingEmail)return message("Request a code first.",true);
 if(!/^\d{8}$/.test(token))return message("Enter the 8-digit code from your email.",true);
 const r=await supabase.auth.verifyOtp({email:pendingEmail,token,type:"email"});
 if(r.error)return message(r.error.message,true);
 message("Signed in successfully.");
}
async function googleLogin(){
 const r=await supabase.auth.signInWithOAuth({provider:"google",options:{redirectTo:location.href.split("#")[0]}});
 if(r.error)message(r.error.message,true);
}
async function comment(){
 if(!currentUser)return message("Sign in before commenting.",true);
 const body=$("community-comment-input").value.trim();if(!body)return message("Write a comment first.",true);
 const r=await supabase.from("comments").insert({game:game,code:code(),user_id:currentUser.id,body:body});
 if(r.error)return message(r.error.message,true);
 $("community-comment-input").value="";message("Comment posted.");await load();
}
async function feedback(status){
 if(!currentUser)return message("Sign in before sending feedback.",true);
 const r=await supabase.from("code_feedback").upsert({game:game,code:code(),user_id:currentUser.id,status:status},{onConflict:"game,code,user_id"});
 if(r.error)return message(r.error.message,true);
 message("Feedback recorded. It does not automatically change the code's official status.");await load();
}
$("community-code").addEventListener("change",load);
$("community-email-send").addEventListener("click",emailLogin);\n$("community-email-verify").addEventListener("click",verifyEmailCode);
$("community-google").addEventListener("click",googleLogin);
$("community-comment-send").addEventListener("click",comment);
document.querySelectorAll("[data-feedback]").forEach(b=>b.addEventListener("click",()=>feedback(b.dataset.feedback)));
$("community-signout").addEventListener("click",async()=>{await supabase.auth.signOut();message("Signed out.");});
supabase.auth.onAuthStateChange(()=>setTimeout(refresh,0));
fetch("/codes.json").then(r=>r.json()).then(d=>{
 const list=d[game]||[];
 $("community-code").innerHTML=list.length?list.map(x=>'<option value="'+esc(x.code)+'">'+esc(x.code)+'</option>').join(""):'<option value="">No codes listed</option>';
 load();
}).catch(()=>message("Could not load code list.",true));
refresh();
