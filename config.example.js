// For a restricted team-only deployment, use an authenticated private web host.
// The Supabase publishable/anon key is allowed in browser JavaScript ONLY with RLS.
// Copy to config.js when deploying behind a private host. Never put server service-role secrets here.
window.DESK_CONFIG={
  supabaseUrl:'https://YOUR_PROJECT.supabase.co',
  supabaseAnonKey:'YOUR_SUPABASE_PUBLISHABLE_KEY'
};
