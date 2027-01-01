/* Shared, wordless discovery UI. Adult keyboard setup is deliberately separate. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.HandheldHub=api;})(globalThis,function(){
'use strict';
// Stars are gone from the hub; a removed player's old ones still go with the rest of their data.
const oldFavorites='handheld:favorites:v1';
function createState(){
 return {view:'library',detail:null,show(view){if(!['library','store','options'].includes(view))throw Error('Unknown view');this.view=view;this.detail=null;},select(game){this.detail=game;}};
}
/* look:icons drawn by scripts/look/build.py */
const paths={
 controller:'M7 5h10v1h-10zM4 6h16v2h-16zM3 8h18v1h-18zM2 9h5v2h-5zM15 9h2v4h-2zM18 9h4v1h-4zM18 20h4v1h-4zM19 10h3v2h-3zM2 11h8v1h-8zM1 12h9v2h-9zM18 12h5v4h-5zM1 14h3v4h-3zM5 14h2v1h-2zM9 14h6v1h-6zM5 15h12v1h-12zM5 16h13v1h-13zM20 16h3v2h-3zM5 17h14v1h-14zM1 18h7v1h-7zM16 18h7v1h-7zM1 19h6v1h-6zM17 19h6v1h-6zM2 20h4v1h-4zM3 21h2v1h-2zM19 21h2v1h-2z',trash:'M8 1h8v3h-8zM2 4h20v4h-20zM5 8h3v7h-3zM5 18h3v2h-3zM9 8h2v7h-2zM9 18h2v1h-2zM13 8h2v7h-2zM13 18h2v1h-2zM16 8h3v7h-3zM16 18h3v2h-3zM5 15h6v3h-6zM13 15h6v3h-6zM5 20h14v2h-14zM6 22h12v2h-12z',library:'M2 2h9v4h-9zM2 9h9v8h-9zM2 20h9v4h-9zM13 2h9v4h-9zM13 9h9v8h-9zM13 20h9v4h-9zM2 6h2v3h-2zM2 17h2v3h-2zM9 6h2v3h-2zM9 17h2v3h-2zM13 6h2v3h-2zM13 17h2v3h-2zM20 6h2v3h-2zM20 17h2v3h-2z',store:'M9 1h6v1h-6zM8 2h8v1h-8zM7 3h10v1h-10zM7 4h3v2h-3zM14 4h3v2h-3zM3 6h18v2h-18zM2 8h20v2h-20zM2 20h20v2h-20zM2 23h20v1h-20zM2 10h3v10h-3zM19 10h3v10h-3zM1 22h22v1h-22z',options:'M9 0h6v3h-6zM9 8h6v1h-6zM9 15h6v1h-6zM9 21h6v3h-6zM5 2h2v1h-2zM5 21h2v1h-2zM17 2h2v1h-2zM17 21h2v1h-2zM4 3h16v1h-16zM4 20h16v1h-16zM3 4h18v1h-18zM3 19h18v1h-18zM2 5h9v1h-9zM2 18h9v1h-9zM13 5h9v1h-9zM13 18h9v1h-9zM2 6h4v1h-4zM2 17h4v1h-4zM7 6h2v1h-2zM7 17h2v1h-2zM15 6h2v1h-2zM15 17h2v1h-2zM18 6h4v1h-4zM18 17h4v1h-4zM3 7h4v2h-4zM3 16h4v1h-4zM10 7h4v1h-4zM17 7h4v2h-4zM17 16h4v1h-4zM0 9h6v2h-6zM0 13h6v2h-6zM8 9h8v2h-8zM8 14h8v1h-8zM18 9h6v2h-6zM18 13h6v2h-6zM0 11h5v2h-5zM7 11h3v2h-3zM14 11h3v2h-3zM19 11h5v2h-5zM8 13h3v1h-3zM13 13h3v1h-3zM1 15h6v1h-6zM17 15h6v1h-6zM11 16h2v1h-2z',wifi:'M9 4h6v1h-6zM6 5h12v1h-12zM3 6h18v1h-18zM2 7h8v1h-8zM14 7h8v1h-8zM1 8h5v1h-5zM18 8h5v1h-5zM0 9h5v1h-5zM11 9h2v1h-2zM11 18h2v4h-2zM19 9h5v1h-5zM1 10h2v1h-2zM7 10h10v1h-10zM7 16h10v1h-10zM21 10h2v1h-2zM5 11h14v1h-14zM4 12h5v1h-5zM15 12h5v1h-5zM4 13h3v1h-3zM17 13h3v1h-3zM5 14h1v1h-1zM10 14h4v1h-4zM18 14h1v1h-1zM8 15h8v1h-8zM8 17h2v1h-2zM14 17h2v1h-2z',update:'M11 1h2v1h-2zM11 9h2v1h-2zM11 15h2v4h-2zM10 2h4v1h-4zM10 10h4v1h-4zM9 3h6v1h-6zM9 11h6v1h-6zM8 4h8v1h-8zM8 12h8v1h-8zM7 5h4v1h-4zM13 5h4v1h-4zM6 6h4v1h-4zM14 6h4v1h-4zM5 7h4v1h-4zM15 7h4v1h-4zM4 8h4v1h-4zM16 8h4v1h-4zM3 9h4v1h-4zM17 9h5v1h-5zM2 10h4v1h-4zM18 10h4v1h-4zM2 11h3v1h-3zM19 11h3v1h-3zM2 12h2v7h-2zM20 12h2v7h-2zM7 13h10v2h-10zM7 15h3v1h-3zM14 15h3v1h-3zM2 19h20v4h-20z',retry:'M2 1h2v3h-2zM2 10h2v2h-2zM8 2h8v1h-8zM8 21h8v1h-8zM6 3h12v1h-12zM6 20h12v1h-12zM2 4h17v1h-17zM2 5h7v2h-7zM2 9h7v1h-7zM16 5h4v1h-4zM17 6h4v1h-4zM17 17h4v1h-4zM1 7h8v2h-8zM18 7h3v1h-3zM18 16h3v1h-3zM19 8h3v7h-3zM2 12h3v4h-3zM18 15h4v1h-4zM3 16h3v1h-3zM3 17h4v1h-4zM4 18h4v1h-4zM15 18h5v1h-5zM5 19h14v1h-14zM12 22h1v1h-1z',play:'M7 2h1v1h-1zM7 21h1v1h-1zM7 3h3v1h-3zM7 20h3v1h-3zM7 4h5v1h-5zM7 19h5v1h-5zM7 5h6v1h-6zM7 18h6v1h-6zM7 6h8v1h-8zM7 17h8v1h-8zM7 7h2v10h-2zM11 7h6v1h-6zM12 8h6v1h-6zM12 15h6v1h-6zM14 9h6v1h-6zM14 14h6v1h-6zM16 10h5v1h-5zM16 13h5v1h-5zM17 11h6v2h-6zM11 16h5v1h-5z',back:'M13 2h2v1h-2zM13 21h2v1h-2zM12 3h4v1h-4zM12 20h4v1h-4zM11 4h5v1h-5zM11 19h5v1h-5zM10 5h5v1h-5zM10 18h5v1h-5zM9 6h5v1h-5zM9 17h5v1h-5zM8 7h5v1h-5zM8 16h5v1h-5zM7 8h5v1h-5zM7 15h5v1h-5zM6 9h5v1h-5zM6 14h5v1h-5zM5 10h18v1h-18zM5 13h18v1h-18zM4 11h19v2h-19z',phone:'M8 0h8v1h-8zM8 23h8v1h-8zM5 1h14v3h-14zM5 20h14v3h-14zM5 4h2v16h-2zM17 4h2v16h-2zM10 17h4v3h-4z',check:'M20 3h2v1h-2zM19 4h4v1h-4zM18 5h5v1h-5zM17 6h5v1h-5zM16 7h5v1h-5zM15 8h5v1h-5zM14 9h5v1h-5zM3 10h2v1h-2zM13 10h5v1h-5zM2 11h4v1h-4zM12 11h5v1h-5zM2 12h5v1h-5zM11 12h5v1h-5zM3 13h5v1h-5zM10 13h5v1h-5zM4 14h10v1h-10zM5 15h8v1h-8zM6 16h6v1h-6zM7 17h4v1h-4zM8 18h2v1h-2z',pencil:'M14 3h3v1h-3zM13 4h5v1h-5zM13 12h5v1h-5zM12 5h7v1h-7zM11 6h9v1h-9zM11 7h10v1h-10zM10 8h11v1h-11zM9 9h12v1h-12zM8 10h4v1h-4zM14 10h6v1h-6zM7 11h4v1h-4zM14 11h5v1h-5zM6 12h4v1h-4zM5 13h4v1h-4zM12 13h5v1h-5zM4 14h4v1h-4zM11 14h5v1h-5zM3 15h4v1h-4zM10 15h5v1h-5zM3 16h3v1h-3zM9 16h5v1h-5zM3 17h2v1h-2zM8 17h5v1h-5zM3 18h9v1h-9zM3 19h8v1h-8zM3 20h7v1h-7zM3 21h5v1h-5z',swap:'M8 1h8v1h-8zM8 22h8v1h-8zM19 1h2v2h-2zM6 2h11v1h-11zM5 3h16v1h-16zM4 4h5v1h-5zM15 4h6v2h-6zM15 8h6v1h-6zM4 5h4v1h-4zM3 6h4v1h-4zM15 6h7v2h-7zM3 7h3v2h-3zM2 9h4v1h-4zM4 10h1v1h-1zM19 13h1v1h-1zM18 14h4v1h-4zM3 15h6v2h-6zM3 18h6v2h-6zM18 15h3v2h-3zM2 17h7v1h-7zM17 17h4v1h-4zM16 18h4v1h-4zM15 19h5v1h-5zM3 20h16v1h-16zM3 21h2v2h-2zM6 21h12v1h-12z',plus:'M11 3h2v7h-2zM11 14h2v7h-2zM4 10h16v4h-16z',players:'M6 3h6v1h-6zM6 11h6v1h-6zM15 3h2v1h-2zM15 11h2v1h-2zM15 20h2v3h-2zM5 4h8v1h-8zM5 10h8v1h-8zM14 4h5v1h-5zM14 10h5v1h-5zM4 5h10v1h-10zM4 9h10v1h-10zM4 13h10v1h-10zM15 5h4v1h-4zM15 9h4v1h-4zM4 6h3v3h-3zM11 6h3v3h-3zM16 6h3v1h-3zM16 8h3v1h-3zM17 7h3v1h-3zM7 12h4v1h-4zM18 13h3v1h-3zM3 14h12v1h-12zM17 14h5v1h-5zM2 15h14v1h-14zM18 15h4v1h-4zM1 16h4v1h-4zM13 16h4v1h-4zM19 16h4v1h-4zM1 17h3v2h-3zM14 17h3v3h-3zM20 17h3v2h-3zM1 19h2v4h-2zM21 19h2v4h-2z',keyboard:'M1 3h22v12h-22zM1 17h22v4h-22zM1 15h2v2h-2zM6 15h12v2h-12zM21 15h2v2h-2z',adult:'M9 2h6v1h-6zM8 3h8v1h-8zM8 10h8v1h-8zM7 4h10v1h-10zM7 9h10v1h-10zM7 11h10v1h-10zM7 5h3v4h-3zM14 5h3v4h-3zM6 12h12v1h-12zM5 13h4v1h-4zM15 13h4v1h-4zM4 14h4v1h-4zM16 14h4v1h-4zM4 15h3v3h-3zM17 15h3v3h-3zM4 18h2v6h-2zM18 18h2v6h-2z',empty:'M5 2h14v2h-14zM4 4h16v1h-16zM3 5h18v1h-18zM3 6h3v1h-3zM18 6h3v1h-3zM2 7h20v1h-20zM2 10h20v1h-20zM2 19h20v4h-20zM1 8h22v2h-22zM2 11h2v8h-2zM8 11h8v4h-8zM20 11h2v8h-2z',error:'M8 4h7v1h-7zM7 5h10v1h-10zM6 6h12v1h-12zM5 7h4v1h-4zM15 7h3v1h-3zM3 8h5v1h-5zM15 8h4v1h-4zM2 9h5v1h-5zM16 9h4v1h-4zM1 10h5v1h-5zM16 10h5v1h-5zM1 11h3v2h-3zM1 14h3v2h-3zM8 11h3v3h-3zM13 11h3v3h-3zM17 11h5v1h-5zM19 12h3v1h-3zM19 15h3v1h-3zM1 13h2v1h-2zM20 13h3v2h-3zM9 14h6v1h-6zM8 15h8v1h-8zM1 16h21v1h-21zM2 17h19v1h-19zM3 18h17v1h-17zM6 19h11v1h-11z',quit:'M11 0h2v14h-2zM6 3h1v1h-1zM17 3h1v1h-1zM5 4h3v1h-3zM16 4h3v1h-3zM4 5h4v1h-4zM16 5h4v1h-4zM3 6h4v1h-4zM3 17h4v1h-4zM17 6h4v1h-4zM17 17h4v1h-4zM2 7h4v1h-4zM2 15h4v1h-4zM18 7h4v1h-4zM18 15h4v1h-4zM2 8h3v7h-3zM19 8h3v7h-3zM3 16h3v1h-3zM18 16h3v1h-3zM4 18h5v1h-5zM15 18h5v1h-5zM5 19h14v1h-14zM6 20h12v1h-12zM8 21h8v1h-8z',cancel:'M4 3h2v1h-2zM4 20h2v1h-2zM18 3h2v1h-2zM18 20h2v1h-2zM3 4h4v1h-4zM3 18h4v2h-4zM17 4h4v1h-4zM17 19h4v1h-4zM3 5h5v1h-5zM16 5h5v1h-5zM16 18h5v1h-5zM4 6h5v1h-5zM4 17h5v1h-5zM15 6h5v1h-5zM15 17h5v1h-5zM5 7h5v1h-5zM5 16h5v1h-5zM14 7h5v1h-5zM14 16h5v1h-5zM6 8h5v1h-5zM6 15h5v1h-5zM13 8h5v1h-5zM13 15h5v1h-5zM7 9h10v1h-10zM7 14h10v1h-10zM8 10h8v1h-8zM8 13h8v1h-8zM9 11h6v2h-6z',loading:'M11 1h1v1h-1zM11 2h5v1h-5zM11 3h7v1h-7zM11 4h8v1h-8zM16 5h4v1h-4zM16 18h4v1h-4zM17 6h4v1h-4zM17 17h4v1h-4zM18 7h3v1h-3zM18 16h3v1h-3zM18 8h4v1h-4zM19 9h3v7h-3zM2 10h2v2h-2zM2 12h3v4h-3zM3 16h3v1h-3zM3 17h4v1h-4zM4 18h4v1h-4zM5 19h14v1h-14zM6 20h12v1h-12zM8 21h8v1h-8z',down:'M11 0h2v11h-2zM11 16h2v1h-2zM6 8h2v1h-2zM16 8h2v1h-2zM5 9h4v1h-4zM15 9h4v1h-4zM5 10h5v1h-5zM14 10h5v1h-5zM6 11h12v1h-12zM7 12h10v1h-10zM8 13h8v1h-8zM9 14h6v1h-6zM10 15h4v1h-4zM2 16h2v4h-2zM20 16h2v4h-2zM2 20h20v4h-20z',pick:'M5 7h2v1h-2zM17 7h2v1h-2zM4 8h4v1h-4zM16 8h4v1h-4zM4 9h5v1h-5zM15 9h5v1h-5zM5 10h5v1h-5zM14 10h5v1h-5zM6 11h5v1h-5zM13 11h5v1h-5zM7 12h10v1h-10zM8 13h8v1h-8zM9 14h6v1h-6zM10 15h4v1h-4zM11 16h2v1h-2z',alert:'M11 0h2v2h-2zM11 9h2v11h-2zM10 2h4v1h-4zM9 3h6v2h-6zM8 5h8v2h-8zM7 7h10v2h-10zM6 9h4v1h-4zM14 9h4v1h-4zM6 10h3v1h-3zM15 10h3v1h-3zM5 11h3v2h-3zM16 11h3v2h-3zM4 13h3v1h-3zM17 13h3v1h-3zM3 14h4v1h-4zM17 14h4v1h-4zM3 15h3v1h-3zM18 15h3v1h-3zM2 16h4v1h-4zM18 16h4v1h-4zM2 17h3v1h-3zM19 17h3v1h-3zM1 18h4v1h-4zM19 18h4v1h-4zM1 19h3v1h-3zM20 19h3v1h-3zM0 20h24v4h-24z',backspace:'M9 3h13v1h-13zM9 20h13v1h-13zM7 4h15v2h-15zM7 18h15v2h-15zM6 6h16v1h-16zM6 17h16v1h-16zM5 7h4v1h-4zM5 16h4v1h-4zM20 7h2v10h-2zM4 8h4v1h-4zM4 15h4v1h-4zM11 8h2v1h-2zM11 15h2v1h-2zM16 8h2v1h-2zM16 15h2v1h-2zM3 9h4v1h-4zM3 14h4v1h-4zM10 9h4v1h-4zM10 14h4v1h-4zM15 9h4v1h-4zM15 14h4v1h-4zM2 10h4v1h-4zM2 13h4v1h-4zM11 10h7v1h-7zM11 13h7v1h-7zM1 11h4v2h-4zM12 11h5v2h-5z',raise:'M11 7h2v1h-2zM10 8h4v1h-4zM9 9h6v1h-6zM8 10h8v1h-8zM7 11h10v1h-10zM6 12h5v1h-5zM13 12h5v1h-5zM5 13h5v1h-5zM14 13h5v1h-5zM4 14h5v1h-5zM15 14h5v1h-5zM4 15h4v1h-4zM16 15h4v1h-4zM5 16h2v1h-2zM17 16h2v1h-2z',lower:'M5 7h2v1h-2zM17 7h2v1h-2zM4 8h4v1h-4zM16 8h4v1h-4zM4 9h5v1h-5zM15 9h5v1h-5zM5 10h5v1h-5zM14 10h5v1h-5zM6 11h5v1h-5zM13 11h5v1h-5zM7 12h10v1h-10zM8 13h8v1h-8zM9 14h6v1h-6zM10 15h4v1h-4zM11 16h2v1h-2z',tag:'M2 1h9v1h-9zM2 2h11v1h-11zM2 3h12v1h-12zM2 4h13v1h-13zM2 5h2v5h-2zM11 5h5v1h-5zM11 20h5v1h-5zM6 6h3v3h-3zM12 6h5v1h-5zM13 7h5v1h-5zM14 8h5v1h-5zM14 17h5v1h-5zM15 9h5v1h-5zM15 16h5v1h-5zM2 10h3v1h-3zM16 10h5v1h-5zM16 15h5v1h-5zM2 11h4v1h-4zM17 11h5v1h-5zM17 14h5v1h-5zM3 12h4v1h-4zM18 12h5v2h-5zM4 13h4v1h-4zM5 14h4v1h-4zM6 15h4v1h-4zM7 16h4v1h-4zM8 17h4v1h-4zM9 18h9v1h-9zM10 19h7v1h-7zM12 21h3v1h-3zM12 22h2v1h-2z',link:'M14 2h5v1h-5zM14 13h5v1h-5zM12 3h8v1h-8zM11 4h10v1h-10zM10 5h5v1h-5zM18 5h4v1h-4zM18 9h4v1h-4zM10 6h4v1h-4zM10 17h4v1h-4zM19 6h3v3h-3zM10 7h3v1h-3zM8 8h6v1h-6zM6 9h9v1h-9zM5 10h5v1h-5zM5 21h5v1h-5zM12 10h4v1h-4zM17 10h4v1h-4zM4 11h5v1h-5zM13 11h2v1h-2zM16 11h5v1h-5zM3 12h5v1h-5zM9 12h2v1h-2zM15 12h5v1h-5zM3 13h4v1h-4zM8 13h4v1h-4zM2 14h4v1h-4zM2 18h4v1h-4zM9 14h9v1h-9zM2 15h3v3h-3zM10 15h6v1h-6zM11 16h3v1h-3zM9 18h5v1h-5zM3 19h10v1h-10zM4 20h8v1h-8z',unlink:'M7 0h2v7h-2zM17 2h2v1h-2zM15 3h6v1h-6zM13 4h9v1h-9zM12 5h5v1h-5zM19 5h4v1h-4zM19 10h4v1h-4zM1 6h5v4h-5zM12 6h4v1h-4zM20 6h3v1h-3zM20 9h3v1h-3zM12 7h3v1h-3zM21 7h3v2h-3zM3 10h3v1h-3zM2 11h4v2h-4zM18 11h4v2h-4zM1 13h4v1h-4zM1 18h4v1h-4zM18 13h3v1h-3zM1 14h3v1h-3zM1 17h3v1h-3zM18 14h5v4h-5zM0 15h3v2h-3zM9 16h3v1h-3zM8 17h4v1h-4zM15 17h2v7h-2zM7 18h5v1h-5zM2 19h9v1h-9zM3 20h6v1h-6zM5 21h2v1h-2z',clock:'M8 2h8v1h-8zM8 21h8v1h-8zM6 3h12v1h-12zM6 20h12v1h-12zM5 4h14v1h-14zM5 19h14v1h-14zM4 5h4v1h-4zM4 18h4v1h-4zM11 5h2v6h-2zM16 5h4v1h-4zM16 18h4v1h-4zM3 6h4v1h-4zM3 17h4v1h-4zM17 6h4v1h-4zM17 17h4v1h-4zM3 7h3v1h-3zM3 16h3v1h-3zM18 7h3v1h-3zM18 16h3v1h-3zM2 8h3v8h-3zM18 8h4v1h-4zM19 9h3v7h-3zM11 11h3v1h-3zM11 12h5v1h-5zM12 13h5v1h-5zM13 14h3v1h-3zM15 15h1v1h-1z',diagnostics:'M9 0h2v3h-2zM8 3h4v3h-4zM7 6h5v1h-5zM7 7h6v2h-6zM6 9h3v1h-3zM10 9h3v3h-3zM1 10h8v2h-8zM16 10h7v2h-7zM1 12h7v2h-7zM11 12h3v3h-3zM15 12h8v2h-8zM15 14h3v1h-3zM11 15h6v2h-6zM12 17h5v1h-5zM12 18h4v3h-4zM13 21h2v3h-2z',headphones:'M8 2h8v1h-8zM6 3h12v1h-12zM5 4h14v1h-14zM4 5h4v1h-4zM16 5h4v1h-4zM3 6h4v1h-4zM17 6h4v1h-4zM3 7h3v1h-3zM18 7h3v1h-3zM2 8h3v3h-3zM2 14h3v1h-3zM2 18h3v1h-3zM18 8h4v1h-4zM19 9h3v2h-3zM19 14h3v1h-3zM19 18h3v1h-3zM6 10h3v1h-3zM6 22h3v1h-3zM15 10h3v1h-3zM15 22h3v1h-3zM2 11h7v3h-7zM2 19h7v2h-7zM15 11h7v3h-7zM15 19h7v2h-7zM7 14h2v5h-2zM15 14h2v5h-2zM2 15h2v3h-2zM20 15h2v3h-2zM3 21h6v1h-6zM15 21h6v1h-6z'};
const edges={back:'M13 1h2v1h-2zM13 22h2v1h-2zM12 2h1v1h-1zM12 8h1v1h-1zM12 15h1v1h-1zM12 21h1v1h-1zM15 2h1v1h-1zM15 5h1v1h-1zM15 18h1v1h-1zM15 21h1v1h-1zM11 3h1v1h-1zM11 20h1v1h-1zM16 3h1v2h-1zM16 19h1v2h-1zM10 4h1v1h-1zM10 19h1v1h-1zM9 5h1v1h-1zM9 18h1v1h-1zM8 6h1v1h-1zM8 17h1v1h-1zM14 6h1v1h-1zM14 17h1v1h-1zM7 7h1v1h-1zM7 16h1v1h-1zM13 7h1v1h-1zM13 16h1v1h-1zM6 8h1v1h-1zM6 15h1v1h-1zM5 9h1v1h-1zM5 14h1v1h-1zM11 9h12v1h-12zM11 14h12v1h-12zM4 10h1v1h-1zM4 13h1v1h-1zM23 10h1v4h-1zM3 11h1v2h-1z',
 controller:'M7 4h10v1h-10zM4 5h3v1h-3zM17 5h3v1h-3zM3 6h1v2h-1zM20 6h1v2h-1zM2 8h1v1h-1zM2 21h1v1h-1zM21 8h1v1h-1zM21 21h1v1h-1zM1 9h1v3h-1zM1 20h1v1h-1zM7 9h8v1h-8zM17 9h1v1h-1zM17 12h1v1h-1zM17 15h1v1h-1zM17 20h1v1h-1zM22 9h1v3h-1zM22 20h1v1h-1zM7 10h3v1h-3zM14 10h1v3h-1zM17 10h2v2h-2zM10 11h1v2h-1zM0 12h1v8h-1zM23 12h1v8h-1zM10 13h8v1h-8zM4 14h1v4h-1zM7 14h2v1h-2zM15 14h3v1h-3zM18 16h2v1h-2zM19 17h1v1h-1zM8 18h8v1h-8zM7 19h1v1h-1zM16 19h1v1h-1zM6 20h1v1h-1zM5 21h1v1h-1zM18 21h1v1h-1zM3 22h2v1h-2zM19 22h2v1h-2z',
 diagnostics:'M8 0h1v3h-1zM8 12h1v2h-1zM11 0h1v3h-1zM11 17h1v4h-1zM7 3h1v3h-1zM12 3h1v4h-1zM12 21h1v3h-1zM6 6h1v3h-1zM13 7h1v5h-1zM1 9h5v1h-5zM9 9h1v3h-1zM16 9h7v1h-7zM0 10h1v4h-1zM15 10h1v2h-1zM15 21h1v3h-1zM23 10h1v4h-1zM10 12h1v5h-1zM14 12h1v3h-1zM1 14h7v1h-7zM18 14h5v1h-5zM17 15h1v3h-1zM16 18h1v3h-1z',
 headphones:'M8 1h8v1h-8zM8 5h8v1h-8zM6 2h2v1h-2zM16 2h2v1h-2zM5 3h1v1h-1zM5 8h1v1h-1zM5 10h1v1h-1zM18 3h1v1h-1zM18 10h1v1h-1zM4 4h1v1h-1zM4 15h1v3h-1zM19 4h1v1h-1zM19 15h1v3h-1zM3 5h1v1h-1zM20 5h1v1h-1zM2 6h1v2h-1zM2 21h1v1h-1zM7 6h1v1h-1zM16 6h1v1h-1zM21 6h1v2h-1zM21 21h1v1h-1zM6 7h1v1h-1zM6 15h1v3h-1zM17 7h1v2h-1zM17 15h1v3h-1zM1 8h1v13h-1zM22 8h1v13h-1zM5 9h4v1h-4zM15 9h4v1h-4zM9 10h1v13h-1zM14 10h1v13h-1zM5 14h2v1h-2zM5 18h2v1h-2zM17 14h2v1h-2zM17 18h2v1h-2zM3 22h3v1h-3zM18 22h3v1h-3zM6 23h3v1h-3zM15 23h3v1h-3z',
 phone:'M5 0h3v1h-3zM5 23h3v1h-3zM16 0h3v1h-3zM16 23h3v1h-3zM4 1h1v22h-1zM19 1h1v22h-1zM7 4h10v1h-10zM7 5h1v14h-1zM16 5h1v14h-1zM10 16h4v1h-4zM9 17h1v2h-1zM14 17h1v2h-1zM7 19h3v1h-3zM14 19h3v1h-3z',
 players:'M6 2h6v1h-6zM15 2h2v1h-2zM15 12h2v1h-2zM15 14h2v1h-2zM15 23h2v1h-2zM5 3h1v1h-1zM5 11h1v1h-1zM12 3h1v1h-1zM12 11h1v1h-1zM14 3h1v1h-1zM14 5h1v1h-1zM14 7h1v1h-1zM14 9h1v1h-1zM14 11h1v1h-1zM14 13h1v1h-1zM14 20h1v3h-1zM17 3h2v1h-2zM17 11h2v1h-2zM17 16h2v1h-2zM4 4h1v1h-1zM4 10h1v1h-1zM4 17h1v2h-1zM13 4h1v1h-1zM13 10h1v1h-1zM13 17h1v3h-1zM19 4h1v3h-1zM19 8h1v3h-1zM19 17h1v2h-1zM3 5h1v5h-1zM3 13h1v1h-1zM3 19h1v4h-1zM7 6h4v1h-4zM7 8h4v1h-4zM14 6h2v1h-2zM14 8h2v1h-2zM7 7h1v1h-1zM10 7h1v1h-1zM16 7h1v1h-1zM20 7h1v1h-1zM20 19h1v4h-1zM4 12h3v1h-3zM11 12h3v1h-3zM18 12h3v1h-3zM17 13h1v1h-1zM17 17h1v6h-1zM21 13h1v1h-1zM2 14h1v1h-1zM22 14h1v2h-1zM1 15h1v1h-1zM16 15h2v1h-2zM0 16h1v7h-1zM5 16h8v1h-8zM23 16h1v7h-1zM1 23h2v1h-2zM21 23h2v1h-2z',
 quit:'M10 0h1v14h-1zM13 0h1v14h-1zM6 2h1v1h-1zM6 7h1v1h-1zM6 15h1v2h-1zM17 2h1v1h-1zM17 7h1v1h-1zM17 15h1v2h-1zM5 3h1v1h-1zM5 8h1v7h-1zM5 20h1v1h-1zM7 3h1v1h-1zM7 6h1v1h-1zM16 3h1v1h-1zM16 6h1v1h-1zM18 3h1v1h-1zM18 8h1v7h-1zM18 20h1v1h-1zM4 4h1v1h-1zM4 19h1v1h-1zM8 4h1v2h-1zM15 4h1v2h-1zM19 4h1v1h-1zM19 19h1v1h-1zM3 5h1v1h-1zM3 18h1v1h-1zM20 5h1v1h-1zM20 18h1v1h-1zM2 6h1v1h-1zM2 16h1v2h-1zM21 6h1v1h-1zM21 16h1v2h-1zM1 7h1v9h-1zM22 7h1v9h-1zM11 14h2v1h-2zM7 17h2v1h-2zM15 17h2v1h-2zM9 18h6v1h-6zM6 21h2v1h-2zM16 21h2v1h-2zM8 22h8v1h-8z',
 trash:'M8 0h8v1h-8zM8 19h8v1h-8zM7 1h1v2h-1zM16 1h1v2h-1zM2 3h6v1h-6zM16 3h6v1h-6zM1 4h1v4h-1zM22 4h1v4h-1zM2 8h3v1h-3zM8 8h1v7h-1zM8 18h1v1h-1zM11 8h2v11h-2zM15 8h1v7h-1zM15 18h1v1h-1zM19 8h3v1h-3zM4 9h1v13h-1zM19 9h1v13h-1zM5 22h1v2h-1zM18 22h1v2h-1z',
 update:'M11 0h2v1h-2zM11 5h2v1h-2zM11 8h2v1h-2zM10 1h1v1h-1zM10 6h1v1h-1zM10 9h1v1h-1zM10 15h1v1h-1zM10 17h1v1h-1zM13 1h1v1h-1zM13 6h1v1h-1zM13 9h1v1h-1zM13 15h1v1h-1zM13 17h1v1h-1zM9 2h1v1h-1zM9 7h1v1h-1zM9 10h1v1h-1zM14 2h1v1h-1zM14 7h1v1h-1zM14 10h1v1h-1zM8 3h1v1h-1zM8 8h1v1h-1zM8 11h1v1h-1zM15 3h1v1h-1zM15 8h1v1h-1zM15 11h1v1h-1zM7 4h1v1h-1zM7 9h1v1h-1zM7 12h1v1h-1zM16 4h1v1h-1zM16 9h1v1h-1zM16 12h1v1h-1zM6 5h1v1h-1zM6 10h1v1h-1zM6 13h1v3h-1zM17 5h1v1h-1zM17 10h1v1h-1zM17 13h1v3h-1zM5 6h1v1h-1zM5 11h1v1h-1zM18 6h1v1h-1zM18 11h1v1h-1zM4 7h1v1h-1zM4 12h1v6h-1zM19 7h1v1h-1zM19 12h1v6h-1zM3 8h1v1h-1zM20 8h2v1h-2zM2 9h1v1h-1zM22 9h1v14h-1zM1 10h1v13h-1zM7 16h4v1h-4zM13 16h4v1h-4zM4 18h7v1h-7zM13 18h7v1h-7zM2 23h20v1h-20z',
 wifi:'M9 3h6v1h-6zM9 12h6v1h-6zM6 4h3v1h-3zM15 4h3v1h-3zM3 5h3v1h-3zM18 5h3v1h-3zM2 6h1v1h-1zM21 6h1v1h-1zM1 7h1v1h-1zM10 7h4v1h-4zM10 13h4v1h-4zM10 17h4v1h-4zM22 7h1v1h-1zM0 8h1v1h-1zM0 10h1v1h-1zM6 8h4v1h-4zM11 8h2v1h-2zM11 22h2v1h-2zM14 8h4v1h-4zM23 8h1v1h-1zM23 10h1v1h-1zM5 9h1v1h-1zM5 15h1v1h-1zM7 9h4v1h-4zM13 9h4v1h-4zM18 9h1v1h-1zM18 15h1v1h-1zM3 10h4v1h-4zM17 10h4v1h-4zM1 11h2v1h-2zM4 11h1v1h-1zM4 14h1v1h-1zM19 11h1v1h-1zM19 14h1v1h-1zM21 11h2v1h-2zM3 12h1v2h-1zM20 12h1v2h-1zM7 13h2v1h-2zM15 13h2v1h-2zM6 14h1v1h-1zM6 16h1v1h-1zM8 14h2v1h-2zM14 14h2v1h-2zM17 14h1v1h-1zM17 16h1v1h-1zM7 15h1v1h-1zM7 17h1v1h-1zM16 15h1v1h-1zM16 17h1v1h-1zM8 18h3v1h-3zM13 18h3v1h-3zM10 19h1v3h-1zM13 19h1v3h-1z'};
const art={library:'<path fill="#261642" d="M0 0h7v1h-7zM0 6h7v1h-7zM0 9h7v1h-7zM0 15h7v1h-7zM9 0h7v1h-7zM9 6h7v1h-7zM9 9h7v1h-7zM9 15h7v1h-7zM0 1h1v5h-1zM0 10h1v5h-1zM6 1h1v5h-1zM6 10h1v5h-1zM9 1h1v5h-1zM9 10h1v5h-1zM15 1h1v5h-1zM15 10h1v5h-1z"/><path fill="#ff6ec7" d="M1 1h5v1h-5zM1 3h5v3h-5zM1 2h1v1h-1zM3 2h3v1h-3z"/><path fill="#5ffbf1" d="M10 1h5v1h-5zM10 3h5v3h-5zM10 2h1v1h-1zM12 2h3v1h-3z"/><path fill="#fff" d="M2 2h1v1h-1zM2 11h1v1h-1zM11 2h1v1h-1zM11 11h1v1h-1z"/><path fill="#f9f871" d="M1 10h5v1h-5zM1 12h5v3h-5zM1 11h1v1h-1zM3 11h3v1h-3z"/><path fill="#8b9aff" d="M10 10h5v1h-5zM10 12h5v3h-5zM10 11h1v1h-1zM12 11h3v1h-3z"/>',
 store:'<path fill="#261642" d="M5 0h6v1h-6zM4 1h2v1h-2zM10 1h2v1h-2zM4 2h1v2h-1zM11 2h1v2h-1zM11 6h1v1h-1zM1 4h14v1h-14zM1 15h14v1h-14zM1 5h1v10h-1zM14 5h1v8h-1zM14 14h1v1h-1zM3 6h1v1h-1z"/><path fill="#5ffbf1" d="M2 5h10v1h-10zM13 5h1v1h-1zM2 6h1v1h-1zM4 6h7v1h-7zM12 6h2v1h-2zM12 10h2v1h-2zM2 7h12v1h-12zM2 14h12v1h-12zM2 8h4v2h-4zM2 12h4v1h-4zM10 8h4v2h-4zM10 12h4v1h-4zM2 10h2v1h-2zM2 11h3v1h-3zM11 11h3v1h-3zM2 13h5v1h-5zM9 13h6v1h-6z"/><path fill="#fff" d="M12 5h1v1h-1z"/><path fill="#ff6ec7" d="M6 8h4v2h-4zM6 12h4v1h-4zM4 10h8v1h-8zM5 11h6v1h-6zM7 13h2v1h-2z"/>',
 options:'<path fill="#261642" d="M6 0h4v1h-4zM6 5h4v1h-4zM6 10h4v1h-4zM6 15h4v1h-4zM2 1h2v1h-2zM2 14h2v1h-2zM6 1h1v1h-1zM6 14h1v1h-1zM9 1h1v1h-1zM9 14h1v1h-1zM12 1h2v1h-2zM12 14h2v1h-2zM1 2h1v2h-1zM1 12h1v2h-1zM4 2h3v1h-3zM4 13h3v1h-3zM9 2h3v1h-3zM9 13h3v1h-3zM14 2h1v2h-1zM14 12h1v2h-1zM2 4h1v2h-1zM2 10h1v2h-1zM13 4h1v2h-1zM13 10h1v2h-1zM0 6h3v1h-3zM0 9h3v1h-3zM5 6h1v4h-1zM10 6h1v4h-1zM13 6h3v1h-3zM13 9h3v1h-3zM0 7h1v2h-1zM15 7h1v2h-1z"/><path fill="#8b9aff" d="M7 1h2v2h-2zM7 13h2v2h-2zM2 2h2v1h-2zM2 13h2v1h-2zM12 2h2v1h-2zM12 13h2v1h-2zM2 3h12v1h-12zM2 12h12v1h-12zM3 4h10v1h-10zM3 11h10v1h-10zM3 5h3v1h-3zM3 10h3v1h-3zM10 5h3v1h-3zM10 10h3v1h-3zM3 6h2v1h-2zM3 9h2v1h-2zM11 6h2v1h-2zM11 9h2v1h-2zM1 7h4v2h-4zM11 7h4v2h-4z"/><path fill="#e8e0f7" d="M6 6h4v4h-4z"/>'};
const cubbyArt='<path fill="#1a0d2e" d="M6 0h44v2h-44zM4 2h4v2h-4zM48 2h4v2h-4zM2 4h4v2h-4zM2 34h4v2h-4zM2 61h4v2h-4zM50 4h4v2h-4zM50 34h4v2h-4zM50 61h4v2h-4zM2 6h2v28h-2zM52 6h2v28h-2zM11 8h34v2h-34zM11 31h34v2h-34zM9 10h4v2h-4zM9 29h4v2h-4zM43 10h4v2h-4zM43 29h4v2h-4zM9 12h2v17h-2zM45 12h2v17h-2zM17 14h5v7h-5zM39 14h2v1h-2zM39 20h2v1h-2zM37 15h4v1h-4zM37 19h4v1h-4zM35 16h4v1h-4zM35 18h4v1h-4zM35 17h2v1h-2zM23 23h2v1h-2zM31 23h2v1h-2zM23 24h3v1h-3zM30 24h3v1h-3zM24 25h8v1h-8zM25 26h6v1h-6zM4 36h2v2h-2zM50 36h2v2h-2zM2 38h52v2h-52zM0 40h4v2h-4zM0 59h4v2h-4zM52 40h4v2h-4zM52 59h4v2h-4zM0 42h2v17h-2zM54 42h2v17h-2zM12 43h6v1h-6zM12 58h6v1h-6zM38 43h5v1h-5zM38 59h5v1h-5zM12 44h1v4h-1zM12 54h1v4h-1zM17 44h1v4h-1zM17 54h1v4h-1zM37 44h2v1h-2zM37 58h2v1h-2zM42 44h2v1h-2zM42 58h2v1h-2zM37 45h1v3h-1zM37 55h1v3h-1zM43 45h1v3h-1zM43 55h1v3h-1zM7 48h6v1h-6zM7 53h6v1h-6zM17 48h6v1h-6zM17 53h6v1h-6zM33 48h6v1h-6zM33 54h6v1h-6zM42 48h6v1h-6zM42 54h6v1h-6zM7 49h1v4h-1zM22 49h1v4h-1zM32 49h2v1h-2zM32 53h2v1h-2zM37 49h7v1h-7zM37 53h7v1h-7zM47 49h2v1h-2zM47 53h2v1h-2zM32 50h1v3h-1zM38 50h1v3h-1zM42 50h1v3h-1zM48 50h1v3h-1zM4 63h48v2h-48z"/><path fill="#ffd92e" d="M8 2h40v2h-40zM6 4h44v2h-44zM6 34h44v4h-44zM6 61h44v2h-44zM4 6h48v2h-48zM4 33h48v1h-48zM4 40h48v2h-48zM4 60h48v1h-48zM4 8h7v2h-7zM4 31h7v2h-7zM45 8h7v2h-7zM45 31h7v2h-7zM4 10h5v21h-5zM47 10h5v21h-5zM2 42h52v1h-52zM2 43h10v5h-10zM2 54h10v5h-10zM18 43h20v1h-20zM43 43h11v1h-11zM18 44h19v4h-19zM18 55h19v4h-19zM44 44h10v4h-10zM44 55h10v4h-10zM2 48h5v6h-5zM23 48h10v1h-10zM48 48h6v1h-6zM48 54h6v1h-6zM23 49h9v5h-9zM49 49h5v5h-5zM39 50h3v3h-3zM18 54h15v1h-15zM4 59h34v1h-34zM43 59h9v1h-9z"/><path fill="#5ffbf1" d="M13 10h30v2h-30zM13 29h30v2h-30zM11 12h34v2h-34zM11 21h34v2h-34zM11 27h34v2h-34zM11 14h6v7h-6zM22 14h17v1h-17zM22 20h17v1h-17zM41 14h4v2h-4zM41 19h4v2h-4zM22 15h15v1h-15zM22 19h15v1h-15zM22 16h13v3h-13zM39 16h6v1h-6zM39 18h6v1h-6zM37 17h8v1h-8zM11 23h3v3h-3zM18 23h5v2h-5zM25 23h6v1h-6zM33 23h5v2h-5zM42 23h3v3h-3zM26 24h4v1h-4zM18 25h6v1h-6zM32 25h6v1h-6zM11 26h14v1h-14zM31 26h14v1h-14z"/><path fill="#ff6ec7" d="M14 23h4v3h-4zM38 23h4v3h-4z"/><path fill="#6a35c9" d="M13 44h4v5h-4zM13 53h4v5h-4zM8 49h14v4h-14z"/><path fill="#f5359f" d="M39 44h3v1h-3zM39 48h3v1h-3zM39 54h3v1h-3zM39 58h3v1h-3zM38 45h5v3h-5zM38 55h5v3h-5zM34 49h3v1h-3zM34 53h3v1h-3zM44 49h3v1h-3zM44 53h3v1h-3zM33 50h5v3h-5zM43 50h5v3h-5z"/>';
/* look:end */
function faceArt(avatar,Avatars){return avatar==='cubby'?cubbyFace:Avatars.svg(avatar);}
// One color per icon, taken from its button; edges hold the dark rim the big settings pictures wear. The tabs' three have colors of their own.
function icon(name){return art[name]?'<svg class="px art" viewBox="0 0 16 16" aria-hidden="true">'+art[name]+'</svg>':'<svg class="px" viewBox="0 0 24 24" aria-hidden="true">'+(edges[name]?'<path class="edge" d="'+edges[name]+'"/>':'')+'<path d="'+paths[name]+'"/></svg>';}
// Cubby himself, the winking console: the brand mark, and the picture a fresh Cubby's one player wears.
const brand='<svg class="brand-mark px" viewBox="0 0 56 65" aria-hidden="true">'+cubbyArt+'</svg>';
const cubbyFace='<svg class="avatar-art cubby-art px" viewBox="0 0 84 84" aria-hidden="true"><path fill="#1a0d2e" d="M3 0h78v3h3v78h-3v3H3v-3H0V3h3z"/><path fill="#c69bff" d="M3 3h78v78H3z"/><svg x="14" y="10" width="56" height="65" viewBox="0 0 56 65">'+cubbyArt+'</svg></svg>';
// Game updates live here, in the one hub every host mounts: a host that can install
// a game gets updates with nothing to wire up, so no host can be left without them.
// Hosts own only the mechanics: downloading, verifying, and when a version may
// switch (never under a running game). Failed or offline checks leave the current
// release playable and retry on the next check.
// A download the child asked for is busy from the press until it lands: queued waits its turn here.
const installBusy=['queued','checking','downloading','verifying','pending'];
async function sweepGameUpdates(platform,{signal}={}){
 const [games,offers]=await Promise.all([platform.library(),platform.catalog()]);
 const offered=new Set(offers.filter(offer=>offer.manifest_url).map(offer=>offer.id));
 for(const {id} of games){
  signal?.throwIfAborted();
  if(platform.updateOffer ? await platform.updateOffer(id) : offered.has(id))try{await platform.update(id,{signal});}catch{/* Current release stays playable. */}
 }
}
// Hub entry, every five minutes in the hub, and on coming back or back online. These
// deliberately don't consult document.hidden or navigator.onLine: a wrong answer from
// a kiosk browser would silently stop updates, and a needless check costs one manifest.
function startGameUpdates(win,platform){
 if(!platform.update)return {stop(){},idle:()=>Promise.resolve()};
 const controller=new win.AbortController();let running=null,stopped=false;
 function check(){if(!stopped&&!running)running=sweepGameUpdates(platform,{signal:controller.signal}).catch(()=>{}).finally(()=>{running=null;});}
 function visible(){if(!win.document.hidden)check();}
 const timer=win.setInterval(check,5*60*1000);
 win.addEventListener('online',check);win.document.addEventListener('visibilitychange',visible);
 check();
 return {
  // Asked for by a grown-up: a sweep already out may have passed the game they mean, so look afresh after it.
  async check(){await running;check();await running;},
  // Installing or removing a game waits for its turn; hosts run one package job at a time.
  busy:()=>!!running,
  idle:()=>running||Promise.resolve(),
  stop(){if(stopped)return;stopped=true;controller.abort();win.clearInterval(timer);win.removeEventListener('online',check);win.document.removeEventListener('visibilitychange',visible);}
 };
}
// Explicit starter policy is shared by every hub host. A successful seed is
// remembered independently of library emptiness, so uninstall stays intentional.
async function prepareStarter(platform,{id,storage}={}){
 if(!id||!platform.install)return 'disabled';
 if(!/^[a-z0-9][a-z0-9-]{0,79}$/.test(id))throw Error('Invalid starter game');
 if(!storage)throw Error('Starter storage unavailable');
 const key='cubby:starter:v1:'+id;
 if(storage.getItem(key)==='1')return 'done';
 const present=(await platform.library()).some(game=>game.id===id);
 if(!present){
  await platform.install(id,{starter:true});
  if(!(await platform.library()).some(game=>game.id===id))throw Error('Starter not installed');
 }
 storage.setItem(key,'1');return present?'present':'installed';
}
// These sensors belong to the device host, not browser games or their packages.
// `draw` returns a picture, null for no indicator, or throws for an untrusted reading.
function startSensor(indicator,win,path,every,draw){
 indicator.hidden=true;
 if(!['rg353v','rg34xxsp'].includes(win.CubbyDeviceProfile))return ()=>{};
 let stopped=false,timer=null,controller=null,deadline=null,shown='';
 async function refresh(){
  controller=new win.AbortController();
  deadline=win.setTimeout(()=>controller?.abort(),5000);
  try{
   const response=await win.fetch(path,{cache:'no-store',signal:controller.signal});
   if(!response.ok)throw Error('Sensor unavailable');
   const value=await response.json();
   if(stopped)return;
   const picture=draw(value);
   if(picture===null){indicator.hidden=true;return;}
   indicator.setAttribute('role','img');
   if(picture!==shown){indicator.innerHTML=picture;shown=picture;}
   indicator.hidden=false;
  }catch{if(!stopped)indicator.hidden=true;}
  finally{
   win.clearTimeout(deadline);controller=null;
   if(!stopped)timer=win.setTimeout(refresh,every);
  }
 }
 refresh();
 return ()=>{stopped=true;win.clearTimeout(timer);win.clearTimeout(deadline);controller?.abort();};
}
function startBattery(indicator,win){
 return startSensor(indicator,win,'/api/battery',30000,value=>{
  if(value?.available!==true||!Number.isInteger(value.level)||value.level<0||value.level>100||typeof value.charging!=='boolean')throw Error('Battery unavailable');
  indicator.dataset.low=String(value.level<=20);
  indicator.setAttribute('aria-label',(value.charging?'Charging, ':'Battery, ')+value.level+'%');
  return '<svg viewBox="0 0 32 24" aria-hidden="true"><rect class="battery-case" x="2" y="5" width="25" height="14" rx="3"/><path class="battery-tip" d="M29 10v4"/><rect class="battery-fill" x="5" y="8" width="'+(18*value.level/100)+'" height="8" rx="1"/>'+(value.charging?'<path class="battery-bolt" d="m17 2-7 11h5l-1 9 8-12h-6Z"/>':'')+'</svg>';
 });
}
function startHeadphones(indicator,win){
 return startSensor(indicator,win,'/api/headphones/status',3000,value=>{
  if(value?.connected!==true)return null;
  indicator.setAttribute('aria-label','Bluetooth headphones connected');
  return icon('headphones');
 });
}
// Joined to Wi-Fi or not. The slash says it without relying on color.
function startWifi(indicator,win){
 return startSensor(indicator,win,'/api/wifi',10000,value=>{
  if(value?.available!==true||typeof value.connected!=='boolean')throw Error('Wi-Fi unavailable');
  indicator.dataset.connected=String(value.connected);
  indicator.setAttribute('aria-label',value.connected?'Wi-Fi connected':'Wi-Fi not connected');
  return '<svg class="px" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths.wifi+'"/>'+(value.connected?'':'<path class="wifi-slash-gap" d="M4 3l16 18"/><path class="wifi-slash" d="M4 3l16 18"/>')+'</svg>';
 });
}
// Keeps pre-readers out of adult settings: instant for an adult, out of reach of
// a small child. Sums always carry and times stay within the five times table.
function challenge(random=Math.random){
 const int=(lo,hi)=>lo+Math.floor(random()*(hi-lo+1)),op=['+','×'][int(0,1)];
 const n1=op==='+'?int(6,9):int(3,5),n2=op==='+'?int(6,9):int(3,5);
 return {text:"What's "+n1+' '+op+' '+n2+'?',answer:String(op==='+'?n1+n2:n1*n2)};
}
// Catalog data can change while the launcher code and installed games stay put.
function startCatalogChecks(win,refresh){
 if(!win.setInterval)return ()=>{};
 const controller=new AbortController();let stopped=false,running=false;
 async function check(){
  if(stopped||running||win.document?.hidden||win.navigator?.onLine===false)return;
  running=true;try{await refresh({signal:controller.signal});}catch{}finally{running=false;}
 }
 const timer=win.setInterval(check,5*60*1000);
 function stop(){if(stopped)return;stopped=true;controller.abort();win.clearInterval(timer);win.document?.removeEventListener?.('visibilitychange',check);win.removeEventListener('online',check);win.removeEventListener('pagehide',stop);}
 win.document?.addEventListener?.('visibilitychange',check);win.addEventListener('online',check);win.addEventListener('pagehide',stop);
 return stop;
}
function mount(host){
 const doc=host.ownerDocument,win=doc.defaultView;let storage,session;try{storage=win.localStorage;}catch{}try{session=win.sessionStorage;}catch{}
 const prefs=win.HandheldPreferences.preferences,platform=win.HandheldPlatform.createPlatform(win.HandheldPlatformOptions);
 // Players: null on a host that can't keep them apart, where Cubby has one player.
 const Avatars=win.HandheldAvatars,profiles=platform.capabilities?.profiles&&win.HandheldProfiles&&Avatars?win.HandheldProfiles.createProfiles({storage,session,platform}):null;
 let profile=profiles?.current(),profileLoad=0;
 if(profile)platform.setFeedProfile?.(profile);
 const state=createState();
 const starterOptions=win.HandheldPlatformOptions;
 const starterGames=[...new Set((Array.isArray(starterOptions?.starterGames)?starterOptions.starterGames:[starterOptions?.starterGame]).filter(Boolean))];
 const starterGame=starterGames[0];let starterPending=!!starterGame,starterRunning=false,starterFailed=false,starterCurrent=starterGame;
 let launchBusy=false,featured=null,initialViewPending=true;const requested=new Set();
 const gameReturn='cubby:game-return';let returningGame=null;try{returningGame=win.sessionStorage.getItem(gameReturn);win.sessionStorage.removeItem(gameReturn);}catch{}
 let installStates={},library=[],catalog=[],loading={library:true,store:true},failed={library:false,store:false},adult=false,draft=null,cancelCapture=null,disposed=false;
 host.innerHTML='<header class="topbar"><div class="brand">'+brand+'</div><nav class="view-nav" aria-label="Views"><span class="nav-pill" aria-hidden="true"></span></nav><div class="hud"></div></header>'+
  '<section class="view-body"><div class="hero"><div class="hero-backdrop" aria-hidden="true"></div><aside class="detail" hidden></aside><div class="hero-rest" aria-hidden="true"><div class="stage"><img class="rest-media" alt=""></div><div class="rest-hint">'+icon('pick')+'</div><div class="rest-done">'+icon('check')+icon('library')+'</div></div></div><div class="shelf-rail"><div class="shelf"></div></div></section>'+
  '<section class="options-panel" hidden></section><dialog class="adult-setup" aria-label="Adult keyboard setup"></dialog>';
 const device=['rg353v','rg34xxsp'].includes(win.CubbyDeviceProfile);host.classList.toggle('device-hub',device||!!win.CubbyHandheldEmbed);
 const nav=host.querySelector('.view-nav'),body=host.querySelector('.view-body'),backdrop=host.querySelector('.hero-backdrop'),restArt=host.querySelector('.hero-rest img'),shelf=host.querySelector('.shelf'),detail=host.querySelector('.detail'),options=host.querySelector('.options-panel'),dialog=host.querySelector('dialog.adult-setup');
 function button(parent,name,label,fn,cls){const b=doc.createElement('button');b.type='button';b.className=cls||'';b.setAttribute('aria-label',label);b.innerHTML=icon(name);b.addEventListener('click',fn);parent.appendChild(b);return b;}
 function labeledButton(parent,name,label,fn,cls,caption=label){
  const control=button(parent,name,label,fn,cls);
  element(control,'span','setting-label').textContent=caption;
  return control;
 }
 function element(parent,tag,cls){const e=doc.createElement(tag);if(cls)e.className=cls;parent.appendChild(e);return e;}
 const hud=host.querySelector('.hud');
 if(device)hud.classList.add('device-status');
 const headphones=element(hud,'div','headphones-indicator');
 const stopHeadphones=startHeadphones(headphones,win);
 const wifi=element(hud,'div','wifi-indicator');
 const stopWifi=startWifi(wifi,win);
 const battery=element(hud,'div','battery-indicator');
 const stopBattery=startBattery(battery,win);
 // A game runs as the player chosen here: the host has to agree before it starts.
 // Launch splash: the game's store cover fills the screen the moment it is chosen, so there is never a black screen while
 // its page loads; the game page shows the same cover (runtime/game_shell.py) until the game is drawing.
 const splashKey='cubby:splash';let splashNode=null;
 // The picture is the one the stage is already showing (decoded, so it is up at once), handed to the game page as a
 // small JPEG so that page paints it without fetching or decoding anything first; failing that, the cover file.
 // On the local handheld, reuse an already-loaded /media/ derivative directly (zero canvas encode); if the stage fell back
 // to a multi-MB package cover.png, encode a compact 480x320 JPEG so #cubby-splash paints before game scripts block the main thread.
 function splashArt(game){const img=previewShell?.poster,same=state.detail?.id===game.id&&!detail.hidden;if(device){const src=same&&(img?.getAttribute?.('src')||img?.src),ready=same&&!img?.artTimer&&(img?.dataset?.art==='ready'||img?.dataset?.art==='shown'||(img?.complete&&img?.naturalWidth));if(ready&&/^\/media\//.test(src))return src;if(ready&&img?.complete&&img.naturalWidth&&doc.createElement){try{const c=doc.createElement('canvas');c.width=480;c.height=320;const r=Math.max(480/img.naturalWidth,320/img.naturalHeight),w=img.naturalWidth*r,h=img.naturalHeight*r;c.getContext('2d').drawImage(img,(480-w)/2,(320-h)/2,w,h);return c.toDataURL('image/jpeg',0.82);}catch{}}return game.artwork;}if(!doc.createElement)return game.artwork;if(img?.complete&&img.naturalWidth&&same){try{const c=doc.createElement('canvas');c.width=720;c.height=480;const r=Math.max(720/img.naturalWidth,480/img.naturalHeight),w=img.naturalWidth*r,h=img.naturalHeight*r;c.getContext('2d').drawImage(img,(720-w)/2,(480-h)/2,w,h);return c.toDataURL('image/jpeg',0.85);}catch{}}return game.artwork;}
 function splash(game){hideSplash();const art=game&&splashArt(game);if(!art)return;try{win.sessionStorage.setItem(splashKey,art);}catch{}if(!doc.body)return;try{splashNode=element(doc.body,'div','launch-splash');splashNode.style.backgroundImage='url("'+String(art).replace(/["\\]/g,'')+'")';}catch{splashNode=null;}}
 function hideSplash(){try{win.sessionStorage.removeItem(splashKey);}catch{}if(splashNode){try{splashNode.remove();}catch{}splashNode=null;}}
 async function launch(id){if(launchBusy)return;const latest=library.find(game=>game.id===id);if(!latest)return;pausePreview();try{win.sessionStorage.setItem(gameReturn,id);}catch{}splash(latest);if(!platform.launch){if(profiles){launchBusy=true;try{await profiles.enter(profile);}catch{hideSplash();queuePreview();return;}finally{launchBusy=false;}}win.location.href=latest.entrypoint;return;}const opener=doc.activeElement;let launched=false;launchBusy=true;refreshOwnership();try{if(profiles)await profiles.enter(profile);await platform.launch(id);launched=true;}catch{hideSplash();}finally{launchBusy=false;if(!disposed){refreshOwnership();if(!launched&&!detail.hidden&&state.detail?.id===id)queuePreview();if(launched&&doc.activeElement===opener&&state.view==='library'&&state.detail?.id===id)focusView();}}}
 const controllerDialog=element(host,'dialog','controller-setup');controllerDialog.setAttribute('aria-label','Adult controller setup');controllerDialog.tabIndex=-1;
 const calibration=win.HandheldOSD?.calibration;let calibrationTimer=null,rejectTimer=null;
 function closeController(){win.clearTimeout(calibrationTimer);win.clearTimeout(rejectTimer);calibrationTimer=rejectTimer=null;calibration?.cancel();if(controllerDialog.open)controllerDialog.close();options.querySelector('.controller-settings')?.focus();}
 // The controller runs its own setup: press the printed A, B, X, Y and it saves
 // and closes. Start (on a standard pad) or ten idle seconds leave it unchanged;
 // the close button and Escape are extras for a mouse, touch or keyboard.
 function openController(){
  if(!settingsPage||!calibration||controllerDialog.open)return;
  controllerDialog.replaceChildren();
  const close=element(controllerDialog,'button','cancel-controller');close.type='button';close.setAttribute('aria-label','Cancel');close.innerHTML=icon('cancel');close.addEventListener('click',closeController);
  // Wordless: the big glyph is the prompt, a check or alert is the result.
  const prompt=element(controllerDialog,'div','calibration-prompt'),row=element(controllerDialog,'div','calibration-row');
  prompt.setAttribute('role','status');
  const glyphs=['A','B','X','Y'].map(letter=>{const glyph=element(row,'span','calibration-glyph');glyph.textContent=letter;return glyph;});
  let rejected=0;
  function render(step){
   if(!controllerDialog.open)return;
   if(step.phase==='cancelled'||step.phase==='timeout'){closeController();return;}
   const done=step.phase==='saved';
   glyphs.forEach((glyph,i)=>{glyph.classList.toggle('is-set',done||i<step.captured.length);glyph.classList.toggle('is-next',glyph.textContent===step.next);});
   prompt.classList.toggle('waiting',!done&&!step.ready);prompt.classList.toggle('done',done);
   if(step.rejected!==rejected){rejected=step.rejected;prompt.classList.add('rejected');win.clearTimeout(rejectTimer);rejectTimer=win.setTimeout(()=>prompt.classList.remove('rejected'),400);}
   if(done){
    // Storage can be denied in a browser: the mapping still applies until the page changes.
    prompt.innerHTML=icon(step.persisted?'check':'alert');prompt.classList.toggle('unsaved',!step.persisted);prompt.setAttribute('aria-label',step.persisted?'Saved':'Saved for this page only');
    calibrationTimer=win.setTimeout(closeController,step.persisted?1000:3000);
   }else{prompt.textContent=step.next;prompt.setAttribute('aria-label','Press '+step.next);}
  }
  win.HandheldOSD.reset?.();controllerDialog.showModal();controllerDialog.focus();calibration.begin(render);
 }
 controllerDialog.addEventListener('cancel',e=>{e.preventDefault();closeController();});
 const quitDialog=element(host,'dialog','quit-confirm');quitDialog.setAttribute('aria-label','Quit application?');
 let quitting=false,quitTarget=null,powerTimer=null;
 // Phones may have appeared while the dialog was open; focus the current button.
 function closeQuit(){if(quitting)return;quitDialog.close();options.querySelector(quitTarget)?.focus();quitTarget=null;}
 function openQuit(){if(!platform.capabilities.quit||quitting)return;quitTarget='.quit-app';quitDialog.setAttribute('aria-label','Quit application?');quitDialog.replaceChildren();const picture=element(quitDialog,'div','quit-picture');picture.innerHTML=icon('quit');const actions=element(quitDialog,'div','quit-actions');const cancel=labeledButton(actions,'back','Cancel quit',closeQuit,'cancel-quit','Cancel');labeledButton(actions,'quit','Confirm quit',async()=>{if(quitting)return;quitting=true;try{await platform.quit();}catch{quitting=false;closeQuit();}},'confirm-quit','Quit');quitDialog.showModal();cancel.focus();}
 // The device goes dark once the host accepts, so a screen still lit well after
 // that means the request did not take.
 function openPower(mode,glyph,label,busyText){
  if(!platform.capabilities.power||quitting)return;
  quitDialog.setAttribute('aria-label',label+'?');quitDialog.replaceChildren();
  const picture=element(quitDialog,'div','quit-picture');picture.innerHTML=icon(glyph);
  const note=element(quitDialog,'p','power-note');note.setAttribute('role','status');note.textContent=label+'?';
  const actions=element(quitDialog,'div','quit-actions');
  const cancel=labeledButton(actions,'back','Cancel',closeQuit,'cancel-quit');
  const failed=()=>{win.clearTimeout(powerTimer);quitting=false;note.textContent='Could not '+label.toLowerCase()+'. Try again.';for(const b of actions.querySelectorAll('button'))b.disabled=false;cancel.focus();};
  labeledButton(actions,glyph,label,async()=>{
   if(quitting)return;quitting=true;note.textContent=busyText;for(const b of actions.querySelectorAll('button'))b.disabled=true;
   try{await platform.power(mode);if(!disposed)powerTimer=win.setTimeout(failed,30000);}catch{if(!disposed)failed();}
  },'confirm-quit');
  if(!quitDialog.open)quitDialog.showModal();cancel.focus();
 }
 function openPowerMenu(){
  if(!platform.capabilities.power||quitting)return;
  quitTarget='.power-menu';quitDialog.setAttribute('aria-label','Power');quitDialog.replaceChildren();
  const picture=element(quitDialog,'div','quit-picture');picture.innerHTML=icon('quit');
  const actions=element(quitDialog,'div','quit-actions');
  const cancel=labeledButton(actions,'back','Cancel',closeQuit,'cancel-quit');
  labeledButton(actions,'retry','Restart',()=>openPower('reboot','retry','Restart','Restarting…'),'power-restart');
  labeledButton(actions,'quit','Power off',()=>openPower('poweroff','quit','Power off','Powering off…'),'power-off');
  quitDialog.showModal();cancel.focus();
 }
 quitDialog.addEventListener('cancel',e=>{e.preventDefault();closeQuit();});
 const uninstallDialog=element(host,'dialog','uninstall-confirm');uninstallDialog.setAttribute('aria-label','Uninstall game? Saves are kept');
 // Every game picture says where it stands in data-art, and hub.css draws the rest: "loading" is a turning ring,
 // "failed" a faint Cubby, "shown" fades a cover in that was waited for, "ready" is one that was there at once.
 // Its box is the same in all four, so nothing moves when a cover lands.
 // A shelf card carries its picture's state too (data-cover), so hub.css can keep a card off the shelf until its cover
 // is here: covers arrive one by one into their own places, and no empty square is ever drawn for one still on its way.
 function artState(image,state){if(image.artTimer){win.clearTimeout(image.artTimer);image.artTimer=null;}if(state===null)delete image.dataset.art;else if(image.dataset.art!==state)image.dataset.art=state;
  const card=image.parentElement;if(card?.classList&&(card.classList.contains('game-card')||card.classList.contains('shelf-copy'))&&card.dataset){if(state===null)delete card.dataset.cover;else if(card.dataset.cover!==state)card.dataset.cover=state;}
  // The big picture still on its way: its buttons wait with it, dimmed, so the screen reads as loading and not as a game.
  if(card?.classList?.contains('stage'))detail.classList.toggle('is-waiting',state==='loading');}
 function artWaiting(image){
  if(image.complete&&image.naturalWidth){artState(image,'ready');return;}
  // A reused picture keeps the last cover up for a moment, so browsing through fetched covers never blinks.
  if(image.dataset.art==='ready'||image.dataset.art==='shown'){if(!image.artTimer)image.artTimer=win.setTimeout(()=>{image.artTimer=null;artState(image,'loading');},160);}
  else artState(image,'loading');
 }
 function artLoaded(image,event){if(event){if(event.artSeen)return;event.artSeen=true;}artState(image,image.dataset.art==='loading'?'shown':'ready');}
 function artFailed(image,event){
  if(event){if(event.artSeen)return;event.artSeen=true;}
  const fallback=image.dataset.mediaFallback;
  if(fallback){delete image.dataset.mediaFallback;image.src=fallback;artWaiting(image);}else artState(image,'failed');
 }
 function watchArt(image){image.addEventListener('load',event=>artLoaded(image,event));image.addEventListener('error',event=>artFailed(image,event));}
 function showArt(image,url){image.alt='';watchArt(image);image.src=url;artWaiting(image);}
 let uninstallTarget=null,uninstallBusy=false,uninstallPreview=null;
 function closeUninstall(done=false){if(uninstallBusy)return;if(done!==true)win.CubbyDiagnostic?.('trash-cancel');uninstallDialog.close();uninstallTarget=null;refreshOwnership();(detail.querySelector('.uninstall-game')||primaryAction()||cardsById.get(state.detail?.id))?.focus();if(!detail.hidden&&(startPreview||uninstallPreview?.isConnected))queuePreview();uninstallPreview=null;}
 function openUninstall(game){
  if(!platform.capabilities?.uninstall||uninstallBusy||launchBusy||!library.some(x=>x.id===game.id))return;
  win.CubbyDiagnostic?.('trash-open');
  uninstallTarget={...game};const video=detail.querySelector('video');uninstallPreview=video&&!video.paused?video:null;pausePreview();uninstallDialog.replaceChildren();
  const picture=element(uninstallDialog,'div','uninstall-picture');showArt(element(picture,'img'),game.artwork);
  const symbol=element(picture,'span','uninstall-symbol');symbol.innerHTML=icon('trash');
  const actions=element(uninstallDialog,'div','uninstall-actions');const cancel=button(actions,'back','Cancel uninstall',closeUninstall,'cancel-uninstall');
  button(actions,'trash','Confirm uninstall; keep saves',confirmUninstall,'confirm-uninstall');
  uninstallDialog.showModal();cancel.focus();win.CubbyDiagnostic?.('trash-shown');
 }
 async function confirmUninstall(){
  if(uninstallBusy||!uninstallTarget)return;
  const target=uninstallTarget,id=target.id;
  win.CubbyDiagnostic?.('trash-confirm');
  uninstallDialog.querySelector('.uninstall-error')?.remove();
  // Waiting on the update sweep is not deletion. Back must still work and a
  // cancelled request must never fire later, even if the same title is reopened.
  if(gameUpdates.busy?.()){
   if(target.waiting)return;
   target.waiting=true;win.CubbyDiagnostic?.('trash-wait');
   const remove=uninstallDialog.querySelector('.confirm-uninstall');
   remove.disabled=true;remove.innerHTML=icon('clock');
   uninstallDialog.querySelector('.cancel-uninstall').focus();
   await gameUpdates.idle();
   if(disposed||uninstallTarget!==target)return;
   target.waiting=false;remove.innerHTML=icon('trash');
  }
  uninstallBusy=true;uninstallDialog.classList.add('busy');
  for(const b of uninstallDialog.querySelectorAll('button'))b.disabled=true;
  try{
   win.CubbyDiagnostic?.('trash-request');
   await platform.uninstall(id);if(disposed)return;
   // Removal has committed. Do not hold the modal or controller hostage to
   // a slow feed. The existing shelf already has the offer to show again.
   hideDetail();library=library.filter(game=>game.id!==id);
   renderGrid();uninstallBusy=false;closeUninstall(true);
   (selectedCard()||shelf.querySelector('.game-card')||tabs[state.view]).focus();
   win.CubbyDiagnostic?.('trash-done');
   refreshLibrary();refreshCatalog();
  }catch{
   if(disposed)return;win.CubbyDiagnostic?.('trash-failed');const failure=element(uninstallDialog,'span','uninstall-error');failure.setAttribute('role','status');failure.setAttribute('aria-label','Unable to uninstall; try again');failure.innerHTML=icon('alert');
   uninstallBusy=false;for(const b of uninstallDialog.querySelectorAll('button'))b.disabled=false;uninstallDialog.querySelector('.cancel-uninstall').focus();
  }finally{uninstallBusy=false;uninstallDialog.classList.remove('busy');for(const b of uninstallDialog.querySelectorAll('button'))b.disabled=false;if(!disposed)refreshOwnership();}
 }
 uninstallDialog.addEventListener('cancel',e=>{e.preventDefault();closeUninstall();});
 const saveDialog=element(host,'dialog','save-management');saveDialog.setAttribute('aria-label','Game saves');
 // With more than one player, the adult first picks whose saves; saveProfile is
 // that player, or undefined on a Cubby with one player, exactly as before players.
 let saveBusy=false,saveIds=[],saveProfile;
 const manyPlayers=()=>!!profiles&&profiles.list().length>1;
 function closeSaveManagement(){if(saveBusy)return;stopFactoryHold();saveDialog.close();adult=false;tabs.options.focus();}
 // L and R together is also the way out of a page: while they fill the bar, they are not that.
 function saveBack(){if(saveDialog.querySelector('.cancel-factory')){if(!(saveDialog.querySelector('.factory-hold')&&shouldersHeld()))leaveFactoryReset();return;}if(saveDialog.querySelector('.cancel-reset'))renderSaveList();else if(saveDialog.querySelector('.choose-save,.close-saves')&&saveProfile&&manyPlayers())renderSavePlayers();else closeSaveManagement();}
 function saveText(parent,tag,text,cls){const node=element(parent,tag,cls);node.textContent=text;return node;}
 function saveButton(parent,label,fn,cls){const b=saveText(parent,'button',label,cls);b.type='button';b.addEventListener('click',fn);return b;}
 // A copy's saves are named by its game and its feed: its title alone matches the plain game's row.
 let copyNames={};
 function saveTitle(id){
  const copy=String(id).includes('~'),plain=copy?id.slice(0,id.indexOf('~')):id;
  const title=[...library,...catalog].find(game=>game.id===id)?.title||[...library,...catalog].find(game=>(game.game||game.id)===plain)?.title||plain;
  return copy?title+' · '+(copyNames[id]||'another feed'):title;
 }
 function playerName(id){return profiles?.list().find(x=>x.id===id)?.name||'';}
 function playerFace(parent,id){const p=profiles.list().find(x=>x.id===id),face=element(parent,'span','player-face');face.innerHTML=faceArt(p.avatar,Avatars);return face;}
 function saveHeading(){saveDialog.replaceChildren();const heading=saveText(saveDialog,'h1','Game saves');if(saveProfile&&manyPlayers()){heading.textContent=playerName(saveProfile);heading.prepend?.(playerFace(heading,saveProfile));heading.classList.add('player-heading');}}
 function renderSavePlayers(){
  saveProfile=undefined;saveDialog.replaceChildren();button(saveDialog,'back','Back',closeSaveManagement,'close-players dialog-back');
  const rows=element(saveDialog,'div','save-rows');
  for(const p of profiles.list()){const b=saveButton(rows,p.name,()=>loadSaves(p.id),'choose-player');b.prepend?.(playerFace(b,p.id));}
  rows.querySelector('.choose-player').focus();factoryEntry(()=>renderSavePlayers());
 }
 function renderSaveList(message=''){
  saveHeading();saveText(saveDialog,'p','Delete a game’s saved progress to start it fresh. The game stays installed.');
  const feedback=saveText(saveDialog,'p',message,'save-feedback');feedback.setAttribute('role','status');
  if(!saveIds.length)saveText(saveDialog,'p','No saved games.');
  const rows=element(saveDialog,'div','save-rows');
  for(const id of saveIds)saveButton(rows,saveTitle(id),()=>confirmSaveReset(id),'choose-save');
  saveButton(saveDialog,'Back',saveBack,'close-saves').focus();factoryEntry(()=>renderSaveList());
 }
 // Factory reset: everything a family put on this Cubby goes, and it starts again at first-time setup. It is asked
 // for on one screen, which opens with Cancel under the cursor, and then done only by holding L and R together while a
 // bar fills: no run of stray presses, and no child mashing A, can do it. Letting go empties the bar.
 const FACTORY_HOLD_MS=3000;
 let factoryBack=null,factoryTimer=null;
 function shouldersHeld(){try{return Array.from(win.navigator?.getGamepads?.()||[]).some(pad=>pad&&pad.buttons?.[4]?.pressed&&pad.buttons?.[5]?.pressed);}catch{return false;}}
 function stopFactoryHold(){if(factoryTimer!==null){win.clearInterval(factoryTimer);factoryTimer=null;}}
 function leaveFactoryReset(){stopFactoryHold();factoryBack?.();}
 function factoryEntry(back){if(!platform.factoryReset)return;saveButton(saveDialog,'Factory reset…',()=>{if(!saveBusy){factoryBack=back;confirmFactoryReset(1);}},'factory-reset');}
 function confirmFactoryReset(step){
  if(saveBusy)return;stopFactoryHold();saveDialog.replaceChildren();saveText(saveDialog,'h1','Factory reset');
  saveText(saveDialog,'p',step===1?'Erase everything on this Cubby? Every player, every saved game, every installed game, its Wi-Fi and its paired phones are removed. Cubby’s own software stays.':'This cannot be undone. To erase this Cubby, hold L and R together until the bar fills. Let go to stop.');
  const feedback=saveText(saveDialog,'p','','save-feedback');feedback.setAttribute('role','status');
  let bar=null;
  if(step===2){bar=element(saveDialog,'progress','factory-hold');bar.max=100;bar.value=0;bar.setAttribute('aria-label','Hold L and R to erase');}
  const actions=element(saveDialog,'div','save-actions');
  const cancel=saveButton(actions,'Cancel',leaveFactoryReset,'cancel-factory cancel-reset');
  if(step===1)saveButton(actions,'Erase everything',()=>{if(!saveBusy)confirmFactoryReset(2);},'confirm-reset confirm-factory');
  else{
   let held=0;
   factoryTimer=win.setInterval(async()=>{
    if(disposed||saveBusy||!saveDialog.open){stopFactoryHold();return;}
    held=shouldersHeld()?held+50:0;bar.value=Math.min(100,held/FACTORY_HOLD_MS*100);
    if(held<FACTORY_HOLD_MS)return;
    stopFactoryHold();saveBusy=true;feedback.textContent='Erasing… The Cubby will restart.';cancel.disabled=true;
    try{await platform.factoryReset();}
    catch{if(disposed)return;saveBusy=false;bar.value=0;feedback.textContent='This Cubby could not be reset just now. Close any game and try again.';cancel.disabled=false;cancel.focus();}
   },50);
  }
  cancel.focus();
 }
 function confirmSaveReset(id){
  if(saveBusy)return;saveHeading();saveText(saveDialog,'h2',saveTitle(id));
  saveText(saveDialog,'p','Delete all saved progress for this game? This cannot be undone. Other games and Cubby settings will not change.');
  const feedback=saveText(saveDialog,'p','','save-feedback');feedback.setAttribute('role','status');
  const actions=element(saveDialog,'div','save-actions');
  const cancel=saveButton(actions,'Cancel',()=>renderSaveList(),'cancel-reset');
  saveButton(actions,'Delete saves',async()=>{
   if(saveBusy)return;saveBusy=true;feedback.textContent='Deleting…';for(const b of saveDialog.querySelectorAll('button'))b.disabled=true;
   try{await platform.resetGameSaves(id,saveProfile);if(disposed)return;saveIds=saveIds.filter(saved=>saved!==id);saveBusy=false;renderSaveList('Saves deleted. This game will start fresh.');}
   catch{if(disposed)return;feedback.textContent='Saves could not be fully deleted. Try again.';for(const b of saveDialog.querySelectorAll('button'))b.disabled=false;cancel.focus();}
   finally{saveBusy=false;}
  },'confirm-reset');cancel.focus();
 }
 async function loadSaves(player){
  saveProfile=player;saveHeading();saveText(saveDialog,'p','Loading saved games…');saveButton(saveDialog,'Back',saveBack,'close-saves').focus();
  try{
   const ids=await platform.savedGames(saveProfile),named={};
   if(platform.copyFeed)for(const id of ids)if(id.includes('~'))try{const feed=await platform.copyFeed(id,saveProfile);if(feed)named[id]=feed.name;}catch{}
   if(disposed||!saveDialog.open||saveProfile!==player)return;saveIds=ids;copyNames=named;renderSaveList();
  }
  catch{if(disposed||!saveDialog.open||saveProfile!==player)return;saveHeading();saveText(saveDialog,'p','Saved games could not be loaded. Close this page and try again.','save-feedback').setAttribute('role','status');saveButton(saveDialog,'Back',saveBack,'close-saves').focus();}
 }
 function openSaveManagement(){
  if(adult)return;adult=true;saveProfile=undefined;saveDialog.replaceChildren();saveDialog.showModal();
  if(manyPlayers())renderSavePlayers();else loadSaves(profiles?profile:undefined);
 }
 saveDialog.addEventListener('cancel',e=>{e.preventDefault();if(saveBusy)return;saveBack();});
 // Phones: a grown-up pairs a phone by scanning a code. Who is paired, and everything
 // sent between them, is decided in link.js; this is only its settings page.
 const phoneHeading='Manage from your phone';
 const linkDialog=element(host,'dialog','save-management phone-link');linkDialog.setAttribute('aria-label',phoneHeading);
 let link=null,linkWatch=null,linkBusy=false,stopPhoneNotice=null;
 function phoneNotice(){
  if(settingsPage==='main')options.querySelector('.manage-link')?.classList.toggle('has-notice',!!link?.requests?.().length);
 }
 win.CubbyLink?.ready?.then(value=>{if(disposed||!value)return;link=value;link.setGamesProvider?.(()=>platform.installedGames());
  if(link.requests)stopPhoneNotice=link.onChange(phoneNotice);
  // A paired phone sees every player's feeds and may change them: its grown-up paired it
  // from behind the question. Changes wait on the line until this hub is the page showing.
  if(platform.feedSettings&&platform.setPlayerFeeds&&link.settings&&link.setSettingsProvider){link.setSettingsProvider(async()=>({feeds:await platform.feedSettings(),...(platform.setDeviceName?{name:platform.deviceName()}:{}),...(phoneStore()||{}),...(await phoneVersions()),...(updateInfo&&platform.updateNow?{update:updateInfo}:{})}));link.settings.onMessage(message=>phoneSetting(message.body));
   // A host keeps its own copy of this Cubby's name (its updates page, tools on a plugged-in
   // computer): hand it over each time the hub opens, so a host that lost it has it again.
   if(platform.setDeviceName)platform.setDeviceName(platform.deviceName()).catch(()=>{});}
  if(state.view==='options'&&settingsPage==='main'&&!adult){
   // Phones can arrive after the question. Keep the selected action, not its old position.
   const active=doc.activeElement,label=active?.closest?.('.options-panel')===options&&active.getAttribute('aria-label');
   renderOptions();
   if(label)Array.from(options.querySelectorAll('button')).find(b=>b.getAttribute('aria-label')===label)?.focus();
  }});
 // One at a time and never under a save from the feeds page. A change the rules refuse is
 // dropped: the phone then shows what this Cubby really has.
 // What a paired phone may put on this Cubby: the Store of whoever is playing here, as this hub
 // already shows it, and where each game stands. Only games this Store offers can be asked for.
 function phoneStore(){
  if(loading.store||failed.store||!platform.install)return null;
  const owned=new Set(library.map(game=>game.id)),busy=installBusy;
  return {store:{player:profile||null,games:catalog.slice(0,40).map(game=>({id:game.id,title:String(game.title||'').slice(0,120),
   ...(typeof game.artwork==='string'&&/^https:\/\//.test(game.artwork)&&game.artwork.length<=2048?{artwork:game.artwork}:{}),
   state:owned.has(game.id)?'installed':busy.includes(installStates[game.id]?.phase)?'installing':installStates[game.id]?.phase==='error'?'failed':'store'}))}};
 }
 // Which version of each game is here, and which its feed had when a host last read that game's
 // release: every update check reads it, so a phone is told without another request. A version
 // stays known when its download fails, which is when a grown-up most needs to see it.
 const gameVersions=new Map();let checkingGames=false;
 function noteVersions(states){
  let changed=false;
  for(const [id,s] of Object.entries(states)){
   if(!s)continue;const before=gameVersions.get(id),store=typeof s.version==='string'?s.version:before?.store;
   const state=s.phase==='error'?'failed':['downloading','verifying'].includes(s.phase)?'updating':['installed','pending'].includes(s.phase)?'':before?.state||'';
   if(before?.store===store&&(before?.state||'')===state)continue;
   gameVersions.set(id,{store,state});changed=true;
  }
  if(changed)link?.announce?.();
 }
 async function phoneVersions(){
  if(!platform.update||!platform.installedGames)return {};
  try{
   const games={};
   for(const {id,version} of await platform.installedGames()){
    if(typeof version!=='string')continue;const known=gameVersions.get(id);
    games[id]={installed:version,...(known?.store?{store:known.store}:{}),...(known?.state?{state:known.state}:{})};
   }
   return {versions:{checking:checkingGames,games}};
  }catch{return {};}
 }
 // Not waited on: the phone follows it in the announcements.
 function checkGames(){
  if(disposed||checkingGames||!platform.update)return;
  checkingGames=true;
  gameUpdates.check().then(()=>refreshLibrary()).catch(()=>{}).finally(()=>{checkingGames=false;if(!disposed)link?.announce?.();});
 }
 let phoneWork=Promise.resolve();
 function phoneSetting(body){
  const job=phoneWork.then(async()=>{
   // A game from this Store, asked for from the phone: the same install as pressing download here.
   // It is not waited on; the phone follows it in the announcements, which carry each game's state.
   // This Cubby's own software, asked for from the phone: check, download and install, as the updates page does.
   if(body?.update&&typeof body.update==='object'){if(!disposed&&platform.updateNow)try{await platform.updateNow();await refreshNotice();}catch{}return;}
   // Every game here, looked for and updated now instead of at the next five-minute check.
   if(body?.check&&typeof body.check==='object'){checkGames();return;}
   const wanted=body?.install;
   if(wanted&&typeof wanted==='object'){
    const id=wanted.id,busy=installBusy;
    if(!disposed&&typeof id==='string'&&catalog.some(game=>game.id===id)&&!library.some(game=>game.id===id)&&!busy.includes(installStates[id]?.phase))
     installGame(id).finally(()=>{link?.announce?.();});
    return;
   }
   // This Cubby's name: the phone that sent it hears the new one in the announcement that follows.
   const named=body?.name;
   if(named&&typeof named==='object'){if(!disposed&&platform.setDeviceName)try{await platform.setDeviceName(named.value);}catch{}return;}
   const change=body?.feeds;if(disposed||!change||typeof change!=='object')return;
   while(feedBusy&&!disposed)await new Promise(done=>win.setTimeout(done,200));
   let result;try{result=await platform.setPlayerFeeds(change.player,change.config);}catch{return;}
   if(disposed)return;
   if(!result.current){await result.checked;return;}
   // The player at this Cubby: their Store and library follow at once, like a save here.
   // A change that waited for this hub arrives while the first Store load is still out,
   // asked for with the old feeds: let that land, then ask again.
   while(loading.store&&!failed.store&&!disposed)await new Promise(done=>win.setTimeout(done,200));
   try{await catalogChecking;}catch{}
   await refreshCatalog();await refreshLibrary();
   if(!disposed&&feedDialog.open&&!feedSub&&!feedBusy)try{feedConfig=await platform.feedConfig();feedStatuses=await platform.feedStatus?.()||{};if(feedDialog.open&&!feedSub&&!feedBusy)renderFeeds();}catch{}
  });
  phoneWork=job.catch(()=>{});return job;
 }
 function closeLink(){if(linkBusy)return;linkWatch?.();linkWatch=null;linkDialog.close();adult=false;options.querySelector('.manage-link')?.focus();}
 function linkBack(){if(linkBusy)return;if(linkDialog.querySelector('.cancel-reset,.link-code'))renderPhones();else closeLink();}
 function renderPhones(message='',focused=''){
  linkWatch?.();linkDialog.replaceChildren();saveText(linkDialog,'h1',phoneHeading);
  const actionsText=platform.updateNow?'Add games and update this Cubby.':platform.install?'Add games and rename this Cubby.':'Open controls for supported games.';
  saveText(linkDialog,'p',actionsText+' No app to install.');
  const feedback=saveText(linkDialog,'p',message,'save-feedback');feedback.setAttribute('role','status');
  const phones=link.pairings().filter(phone=>phone.confirmed),rows=element(linkDialog,'div','save-rows');
  for(const request of link.requests?.()||[]){
   const b=saveButton(rows,'Pairing request · '+request.number,()=>reviewPhone(request),'review-phone');b.dataset.phone=request.id;
  }
  for(const phone of phones){
   const name=(phone.name||'Phone')+(phone.owner?' · owner':'');
   const b=saveButton(rows,name+(phone.connected?' · connected':''),()=>confirmPhoneRemoval(phone),'choose-save');b.setAttribute('aria-label','Remove '+name);b.dataset.phone=phone.id;
  }
  const actions=element(linkDialog,'div','save-actions');
  const add=saveButton(actions,'Add a phone',showPairingCode,'add-phone');add.dataset.phone='add';saveButton(actions,'Back',linkBack,'close-saves').dataset.phone='back';
  (Array.from(linkDialog.querySelectorAll('button')).find(b=>b.dataset.phone===focused)||rows.querySelector('.review-phone')||add).focus();
  const count=phones.length;linkWatch=link.onChange(()=>{if(linkDialog.open&&!linkBusy&&linkDialog.querySelector('.add-phone'))renderPhones(link.pairings().filter(phone=>phone.confirmed).length>count?'Phone paired.':message,doc.activeElement?.dataset?.phone);});
 }
 function reviewPhone(request){
  linkWatch?.();linkDialog.replaceChildren();saveText(linkDialog,'h1','Pair another phone?');
  saveText(linkDialog,'p','Approve only if the new phone shows this number.');
  saveText(linkDialog,'p',request.number,'pair-number');
  const actions=element(linkDialog,'div','save-actions');
  const cancel=saveButton(actions,'Cancel',()=>renderPhones('',request.id),'cancel-reset');
  async function decide(allow){
   if(linkBusy)return;linkBusy=true;
   let message=allow?'Pairing approved.':'Pairing denied.';
   try{await link.decideRequest(request.id,allow);}catch{message='Could not answer that request.';}
   linkBusy=false;if(!disposed&&linkDialog.open)renderPhones(message);
  }
  saveButton(actions,'Deny',()=>decide(false),'deny-phone');saveButton(actions,'Approve',()=>decide(true),'approve-phone');cancel.focus();
  linkWatch=link.onChange(()=>{if(linkDialog.open&&!linkBusy&&!link.requests().some(item=>item.id===request.id))renderPhones('Request closed.');});
 }
 async function showPairingCode(){
  if(linkBusy)return;linkBusy=true;let address;
  try{address=link.pairingAddress(await link.beginPairing());}catch{linkBusy=false;renderPhones('A code could not be made. Try again.');return;}
  linkBusy=false;if(disposed||!linkDialog.open)return;
  linkWatch?.();linkDialog.replaceChildren();saveText(linkDialog,'h1','Add a phone');
  saveText(linkDialog,'p','Scan this code with your phone’s camera and open the link.');
  const code=element(linkDialog,'div','link-code');code.setAttribute('role','img');code.setAttribute('aria-label','Pairing code');
  const squares=win.CubbyQR.matrix(address),size=squares.length+8;let path='';
  squares.forEach((row,y)=>row.forEach((dark,x)=>{if(dark)path+='M'+(x+4)+' '+(y+4)+'h1v1h-1z';}));
  code.innerHTML='<svg viewBox="0 0 '+size+' '+size+'" shape-rendering="crispEdges"><rect width="'+size+'" height="'+size+'" fill="#fff" stroke="none"/><path d="'+path+'" fill="#000" stroke="none"/></svg>';
  saveButton(linkDialog,'Back',linkBack,'close-saves').focus();
  const known=new Set(link.pairings().filter(phone=>phone.confirmed).map(phone=>phone.id));
  linkWatch=link.onChange(()=>{if(linkDialog.open&&link.pairings().some(phone=>phone.confirmed&&!known.has(phone.id)))renderPhones('Phone paired.');});
 }
 function confirmPhoneRemoval(phone){
  linkWatch?.();linkWatch=null;linkDialog.replaceChildren();saveText(linkDialog,'h1',phoneHeading);saveText(linkDialog,'h2',phone.name||'Phone');
  const effect=phone.owner?(link.pairings().some(p=>p.confirmed&&p.id!==phone.id)?'The next paired phone becomes the owner.':'The next phone to pair becomes the owner.'):'It will stop reaching this Cubby until it is paired again.';
  saveText(linkDialog,'p','Remove this phone? '+effect);
  const actions=element(linkDialog,'div','save-actions');
  const cancel=saveButton(actions,'Cancel',()=>renderPhones(),'cancel-reset');
  saveButton(actions,'Remove phone',async()=>{if(linkBusy)return;linkBusy=true;try{await link.removePairing(phone.id);}catch{}linkBusy=false;if(!disposed&&linkDialog.open)renderPhones('Phone removed.');},'confirm-reset');cancel.focus();
 }
 function openPhones(){if(adult||!link)return;adult=true;linkDialog.replaceChildren();linkDialog.showModal();renderPhones();}
 linkDialog.addEventListener('cancel',e=>{e.preventDefault();linkBack();});
 // Game feeds, like the Players screens, have no words but names: here each feed's name,
 // which an adult typed. A feed is a card: its name, its games' covers, a picture only
 // when it isn't loading right, a switch, and picture buttons. Only entered from the
 // unlocked gear, on every host.
 const feedDialog=element(host,'dialog','save-management feed-management');feedDialog.setAttribute('aria-label','Game feeds');
 let feedBusy=false,feedConfig=null,feedSub=false,feedLoad=0,feedDisabled=[],feedBoard=null,feedStatuses={},feedSave=null;
 function closeFeeds(){if(feedBusy)return;feedLoad++;feedDialog.close();adult=false;options.querySelector('.manage-feeds')?.focus();}
 function feedBack(){if(feedBusy)return;if(feedSub)renderFeeds();else closeFeeds();}
 // sub: an edit or remove step, which ✕ or Back leaves for the list.
 function feedScreen(sub){feedDialog.replaceChildren();feedSub=sub;feedBoard=null;feedSave=null;}
 function feedTop(){feedScreen(false);const top=element(feedDialog,'div','feed-top'),back=iconButton(top,'back','Back',closeFeeds,'close-feeds dialog-back');element(top,'span','feed-heading').innerHTML=icon('store');if(profiles){const player=element(top,'span','feed-player');playerFace(player,profile);saveText(player,'span',playerName(profile),'feed-player-name');}return back;}
 function feedControls(disabled){
  feedDialog.setAttribute('aria-busy',String(disabled));
  if(disabled){feedDisabled=Array.from(feedDialog.querySelectorAll('button,input'),node=>[node,!!node.disabled]);for(const [node] of feedDisabled)node.disabled=true;}
  else{for(const [node,wasDisabled] of feedDisabled)node.disabled=wasDisabled;feedDisabled=[];}
 }
 // Saving shows only on the button pressed: it pulses until the change is stored. How
 // each feed then loaded shows on its card.
 async function saveFeeds(next,trigger,onSaved,onError){
  if(feedBusy)return;feedBusy=true;feedControls(true);trigger?.classList.add('is-busy');
  try{feedConfig=await platform.setFeedConfig(next);if(disposed)return;
   // Drain any old refresh before fetching the newly configured blend.
   try{await catalogChecking;catalog=await platform.catalog();await refreshLibrary();loading.store=false;failed.store=false;feedStatuses=await platform.feedStatus?.()||{};}
   catch{try{feedStatuses=await platform.feedStatus?.()||feedStatuses;}catch{}}
   if(disposed)return;feedBusy=false;feedDisabled=[];onSaved();
  }catch(error){if(disposed)return;feedBusy=false;feedControls(false);trigger?.classList.remove('is-busy');onError?.(error);}
  finally{feedBusy=false;feedDialog.setAttribute('aria-busy','false');}
 }
 function feedChange(feeds,trigger,focus){saveFeeds({schema:1,feeds},trigger,()=>renderFeeds(focus),()=>{if(trigger.getAttribute('role')==='switch')trigger.setAttribute('aria-checked',String(trigger.getAttribute('aria-checked')!=='true'));refuse(trigger);trigger.focus();});}
 // A feed's covers come from the Store's own offers, which remember the feed they came from.
 function feedCovers(feed){return feed.enabled?catalog.filter(offer=>offer?._source?.feed_url===feed.url&&offer.artwork):[];}
 function feedCard(list,feed,index){
  const status=feedStatuses[feed.url]||{},down=feed.enabled&&status.state==='unavailable',stale=feed.enabled&&status.state==='cached';
  const card=element(list,'section','feed-card'+(feed.enabled?'':' is-off')+(down?' is-down':'')+(stale?' is-stale':''));card.setAttribute('aria-label',feed.name);
  const head=element(card,'div','feed-head');saveText(head,'span',feed.name,'feed-title');
  // Not loading: a broken link on a red card. Showing its last saved games: a dim clock.
  if(down||stale){const mark=element(head,'span','feed-mark');mark.innerHTML=icon(down?'unlink':'clock');mark.setAttribute('role','img');mark.setAttribute('aria-label',down?'Not loading':'Saved copy');}
  const toggle=element(head,'button','feed-toggle');toggle.type='button';toggle.setAttribute('role','switch');toggle.setAttribute('aria-checked',String(feed.enabled));toggle.setAttribute('aria-label','Use '+feed.name);element(toggle,'span','feed-knob');
  // The knob slides at once; a switch that couldn't be saved slides back and shakes.
  toggle.addEventListener('click',()=>{if(feedBusy)return;toggle.setAttribute('aria-checked',String(!feed.enabled));feedChange(feedConfig.feeds.map((item,i)=>i===index?{...item,enabled:!item.enabled}:item),toggle,[index,'feed-toggle']);});
  const strip=element(card,'div','feed-covers'),covers=feedCovers(feed);
  for(const offer of covers.slice(0,8))showArt(element(strip,'img'),offer.artwork);
  if(feed.enabled&&!down&&!covers.length&&status.count===0)element(strip,'span','feed-none').innerHTML=icon('empty');
  const tools=element(card,'div','feed-tools');
  for(const [name,label,delta,cls] of [['raise','Move up',-1,'feed-up'],['lower','Move down',1,'feed-down']]){
   const b=iconButton(tools,name,label+': '+feed.name,()=>{const feeds=feedConfig.feeds.slice();[feeds[index],feeds[index+delta]]=[feeds[index+delta],feeds[index]];feedChange(feeds,b,[index+delta,cls]);},cls);
   b.disabled=index+delta<0||index+delta>=feedConfig.feeds.length;
  }
  iconButton(tools,'pencil','Edit '+feed.name,()=>editFeed(index),'feed-edit');
  iconButton(tools,'trash','Remove '+feed.name,()=>confirmRemoveFeed(index),'feed-remove');
 }
 // focus: where to land after a change, [feed index, button class] or 'add'.
 function renderFeeds(focus){
  const back=feedTop(),list=element(feedDialog,'div','feed-rows');
  feedConfig.feeds.forEach((feed,index)=>feedCard(list,feed,index));
  const add=iconButton(list,'plus','Add a game feed',()=>editFeed(),'add-feed');add.disabled=feedConfig.feeds.length>=(win.HandheldGameFeeds?.MAX_FEEDS||16);
  const cards=list.querySelectorAll('.feed-card'),[at,cls]=Array.isArray(focus)?focus:[],card=cards[Math.min(at??0,cards.length-1)];
  // A feed moved to an end lands on its other chevron.
  const pick=focus!=='add'&&card&&[cls,{'feed-up':'feed-down','feed-down':'feed-up'}[cls],'feed-edit'].map(c=>c&&card.querySelector('.'+c)).find(b=>b&&!b.disabled);
  (pick||(!add.disabled&&add)||back).focus();
 }
 function confirmRemoveFeed(index){
  const feed=feedConfig.feeds[index];feedScreen(true);
  const picture=element(feedDialog,'div','remove-picture feed-remove-picture'),art=element(picture,'span','feed-picture'),cover=feedCovers(feed)[0];
  if(cover)showArt(element(art,'img'),cover.artwork);else art.innerHTML=icon('store');
  element(picture,'span','remove-symbol').innerHTML=icon('trash');saveText(feedDialog,'p',feed.name,'feed-title feed-remove-name');
  const actions=element(feedDialog,'div','icon-actions');
  const cancel=iconButton(actions,'cancel','Cancel',()=>renderFeeds([index,'feed-remove']),'cancel-feed');
  const confirm=iconButton(actions,'trash','Remove '+feed.name,()=>saveFeeds({schema:1,feeds:feedConfig.feeds.filter((_,i)=>i!==index)},confirm,()=>renderFeeds([index,'feed-remove']),()=>{refuse(confirm);cancel.focus();}),'remove-confirm feed-remove-confirm');
  cancel.focus();
 }
 // Adding or editing: a name and a web address, each marked by a picture, then ✕ ✓.
 // ✓ stays dim until both can be saved; trying anyway, or a save that fails, shakes the
 // field at fault red (✓ itself when storing failed). On the handheld the shared keyboard
 // types into whichever field was chosen last, as the player name entry does.
 function editFeed(index){
  if(feedBusy)return;feedScreen(true);const current=feedConfig.feeds[index];
  const fields=element(feedDialog,'div','feed-fields'),wraps=new Map();
  function field(art,label,value,cls,max){const wrap=element(fields,'label','feed-field');element(wrap,'span','feed-field-icon').innerHTML=icon(art);const input=element(wrap,'input',cls);input.type='text';input.value=value;input.maxLength=max;input.autocomplete='off';input.spellcheck=false;input.setAttribute('autocapitalize','off');input.setAttribute('aria-label',label);wraps.set(input,wrap);return input;}
  const name=field('tag','Name',current?.name||'','feed-name-input',120),url=field('link','Web address',current?.url||'','feed-url-input',2048);url.inputMode='url';
  const others=feedConfig.feeds.filter((_,i)=>i!==index).map(feed=>feed.url);
  const nameProblem=()=>!name.value.trim()||/[\x00-\x1f\x7f]/.test(name.value);
  function urlProblem(){const raw=url.value.trim();let href=null;try{href=win.HandheldGameFeeds?win.HandheldGameFeeds.feedURL(raw):/^https:\/\/[^/\s]/i.test(raw)?raw:null;}catch{}return !href||others.includes(href);}
  const keys=(device||win.CubbyHandheldEmbed)&&win.HandheldKeyboard?element(feedDialog,'div','feed-keyboard'):null;let typing=null;
  function typeInto(input){if(!keys||typing===input)return;typing=input;for(const [each,wrap] of wraps)wrap.classList.toggle('is-typing',each===input);feedBoard=win.HandheldKeyboard.create({container:keys,field:input,layout:'web',capitalizeFirst:input===name});}
  // A red field turns back as soon as it is fixed; an unfinished one isn't red until tried.
  let save=null;
  function check(){for(const [input,problem] of [[name,nameProblem()],[url,urlProblem()]])if(!problem)input.classList.remove('invalid');save?.classList.toggle('is-dim',nameProblem()||urlProblem());}
  function blame(input){input.classList.add('invalid');refuse(input);if(keys)typeInto(input);else input.focus();}
  function attempt(){
   if(feedBusy)return;const bad=nameProblem()?name:urlProblem()?url:null;if(bad){blame(bad);return;}
   const feeds=feedConfig.feeds.slice(),next={name:name.value.trim(),url:url.value.trim(),enabled:current?.enabled??true};if(current)feeds[index]=next;else feeds.push(next);
   saveFeeds({schema:1,feeds},save,()=>renderFeeds([current?index:feeds.length-1,'feed-edit']),error=>{const message=String(error?.message||'');if(message==='Invalid feed settings')blame(name);else if(/HTTPS URL|already added/.test(message))blame(url);else refuse(save);});
  }
  for(const input of [name,url]){
   input.addEventListener('input',check);input.addEventListener('focus',()=>typeInto(input));
   // Typed keys belong to the field, not to the hub's controls.
   for(const type of ['keydown','keyup'])input.addEventListener(type,event=>{event.stopPropagation();if(type!=='keydown')return;if(event.key==='Enter')attempt();if(event.key==='Escape'){event.preventDefault?.();feedBack();}});
  }
  const actions=element(feedDialog,'div','icon-actions');
  iconButton(actions,'cancel','Cancel',()=>renderFeeds(current?[index,'feed-edit']:'add'),'cancel-feed');
  save=iconButton(actions,'check','Save',attempt,'save-feed');feedSave=attempt;check();
  if(keys){typeInto(name);feedBoard.focus();}else{name.focus();name.select?.();}
 }
 async function loadFeeds(){
  const generation=++feedLoad,back=feedTop();element(feedDialog,'div','feed-wait loading').innerHTML=icon('loading');back.focus();
  try{const config=await platform.feedConfig(),statuses=await platform.feedStatus?.()||{};if(disposed||!feedDialog.open||generation!==feedLoad)return;feedConfig=config;feedStatuses=statuses;renderFeeds();feedDialog.scrollTop=0;}
  catch{if(disposed||!feedDialog.open||generation!==feedLoad)return;feedTop();element(feedDialog,'div','feed-wait').innerHTML=icon('error');iconButton(element(feedDialog,'div','icon-actions'),'retry','Try again',loadFeeds,'retry-feeds').focus();}
 }
 function openFeeds(){if(adult||!settingsPage)return;adult=true;feedDialog.showModal();loadFeeds();}
 feedDialog.addEventListener('cancel',e=>{e.preventDefault();feedBack();});
 // The child's side of players: their face and name at the top of the hub, and a picker
 // of faces. A child's own name is the one word the child hub shows (AGENTS.md); nothing
 // needs reading. The chip opens switching whenever the child wants another player.
 const playerButton=element(host.querySelector('.brand'),'button','player-button');playerButton.type='button';playerButton.hidden=true;playerButton.addEventListener('click',()=>openPicker());
 const playerDisc=element(playerButton,'span','player-disc'),playerLabel=element(playerButton,'span','player-label');
 function renderPlayer(){
  // With players the chip takes the logo's place: a fresh Cubby's chip is the logo.
  const current=profiles&&profiles.list().find(p=>p.id===profile);playerButton.hidden=!current;host.querySelector('.brand').classList.toggle('has-player',!!current);if(!current)return;
  if(playerButton.dataset.avatar!==current.avatar){playerDisc.innerHTML=faceArt(current.avatar,Avatars);playerButton.dataset.avatar=current.avatar;}
  playerLabel.textContent=current.name;playerButton.setAttribute('aria-label',current.name+'. Change player');fitPlayerName();
 }
 // The name shows only whole: if the top bar has no room, the face is enough.
 function fitPlayerName(){playerLabel.hidden=false;win.requestAnimationFrame?.(()=>{playerLabel.hidden=playerLabel.scrollWidth>playerLabel.clientWidth+1;});}
 if(profiles)win.addEventListener('resize',fitPlayerName);
 const picker=element(host,'section','player-picker');picker.hidden=true;picker.setAttribute('aria-label','Who is playing?');
 let picking=false,choosing=false;
 function openPicker(){
  if(!profiles||adult||picking)return;picking=true;pausePreview();renderFaces();
 }
 // Faces, and + while an animal is free. Back always keeps the current player.
 function renderFaces(){
  picker.replaceChildren();kidBoard=null;kidSave=null;
  button(picker,'back','Keep player',closePicker,'picker-back');
  const faces=element(picker,'div','picker-faces'),list=profiles.list(),more=profiles.freeAvatars().length>0;faces.dataset.count=String(list.length+(more?1:0));
  for(const p of list){const face=element(faces,'button','picker-face');face.type='button';face.dataset.profile=p.id;face.setAttribute('aria-label',p.name);element(face,'span','face-disc').innerHTML=faceArt(p.avatar,Avatars);element(face,'span','face-name').textContent=p.name;face.addEventListener('click',()=>choose(p.id));}
  if(more){const plus=element(faces,'button','picker-face picker-plus');plus.type='button';plus.setAttribute('aria-label','New player');element(plus,'span','face-disc').innerHTML=icon('plus');element(plus,'span','face-name');plus.addEventListener('click',kidAnimal);}
  picker.hidden=false;
  (Array.from(faces.querySelectorAll('.picker-face')).find(face=>face.dataset.profile===profile)||faces.querySelector('.picker-face'))?.focus();
 }
 // A child's +: their animal, then their name, with ✕ always going back unchanged. On a
 // fresh Cubby this takes over Cubby itself (same saves); after that it adds a player.
 let kidBoard=null,kidSave=null;
 function kidAnimal(){
  picker.replaceChildren();kidBoard=null;kidSave=null;
  const grid=element(picker,'div','picker-faces kid-animals'),free=profiles.freeAvatars();grid.dataset.count=String(free.length);
  for(const avatar of free){const face=element(grid,'button','picker-face');face.type='button';face.setAttribute('aria-label',Avatars.name(avatar));element(face,'span','face-disc').innerHTML=Avatars.svg(avatar);face.addEventListener('click',()=>kidName(avatar));}
  iconButton(element(picker,'div','kid-actions'),'cancel','Cancel',renderFaces,'kid-cancel');
  grid.querySelector('.picker-face')?.focus();
 }
 function kidName(avatar){
  picker.replaceChildren();
  const box=element(picker,'div','kid-name'),target=profiles.claimTarget();
  const entry=nameEntry(box,{avatar,value:'',keys:true,problem:raw=>profiles.nameProblem(target,raw),cancel:renderFaces,save:async name=>{
   let made;try{made=profiles.claim(avatar,name);}catch{return false;}
   renderPlayer();await choose(made.id);return true;
  }});
  kidBoard=entry.board;kidSave=entry.save;
 }
 function hidePicker(){picking=false;picker.hidden=true;picker.replaceChildren();kidBoard=null;kidSave=null;}
 function closePicker(){if(!picking)return;hidePicker();focusView();resumePreview();}
 async function choose(id){
  if(choosing)return;choosing=true;
  try{await profiles.select(id);}catch{return;}finally{choosing=false;}
  if(disposed)return;usePlayer(id);closePicker();
 }
 function usePlayer(id){const changed=profile!==id;profile=id;platform.setFeedProfile?.(id);renderPlayer();if(changed)reloadPlayerGames();refreshOwnership();}
 // Spatial focus among a few buttons: the nearest one in the pressed direction.
 function nearest(nodes,active,a){
  if(!nodes.includes(active))return null;const from=active.getBoundingClientRect(),x=from.left+from.width/2,y=from.top+from.height/2,horizontal=a==='left'||a==='right',sign=a==='right'||a==='down'?1:-1;let best=active,score=Infinity;
  for(const node of nodes){if(node===active)continue;const r=node.getBoundingClientRect(),dx=r.left+r.width/2-x,dy=r.top+r.height/2-y,primary=(horizontal?dx:dy)*sign,cost=primary+Math.abs(horizontal?dy:dx)*2;if(primary>4&&cost<score){score=cost;best=node;}}
  return best;
 }
 // Adult players page, behind the gear tab's question like every worded page.
 const playerDialog=element(host,'dialog','save-management player-management');playerDialog.setAttribute('aria-label','Players');
 let playerBusy=false;
 function closePlayers(){if(playerBusy)return;playerDialog.close();adult=false;tabs.options.focus();}
 function playersBack(){if(playerBusy)return;if(playerDialog.querySelector('.cancel-player'))renderPlayers();else closePlayers();}
 // Players screens have no words but the players' names: faces, names and picture buttons.
 function iconButton(parent,name,label,fn,cls){return button(parent,name,label,fn,'icon-button '+(cls||''));}
 function refuse(target){target.classList.remove('refused');void target.offsetWidth;target.classList.add('refused');}
 function renderPlayers(){
  playerDialog.replaceChildren();iconButton(playerDialog,'back','Back',closePlayers,'close-players-page dialog-back');
  const rows=element(playerDialog,'div','player-rows'),list=profiles.list();
  for(const p of list){
   // The player playing now wears the picker's ring.
   const row=element(rows,'div','player-row'+(list.length>1&&p.id===profile?' is-playing':''));playerFace(row,p.id);
   saveText(row,'span',p.name,'player-name');
   iconButton(row,'pencil','Rename '+p.name,()=>renamePlayer(p),'rename-player');
   iconButton(row,'swap','Change picture',()=>choosePicture(p),'change-picture');
   // Removing the only player returns the device to a fresh Cubby; Cubby itself stays.
   if(!profiles.fresh())iconButton(row,'trash','Remove '+p.name,()=>confirmRemovePlayer(p),'remove-player');
  }
  // Children add players with + on the hub, so this page only manages them.
  (rows.querySelector('.rename-player')||playerDialog.querySelector('.dialog-back')).focus();
 }
 function choosePicture(p){
  playerDialog.replaceChildren();
  const grid=element(playerDialog,'div','avatar-choices'),used=new Set(profiles.list().map(x=>x.avatar));
  for(const avatar of Avatars.ids){
   if(used.has(avatar)&&avatar!==p.avatar)continue;
   const choice=element(grid,'button','avatar-choice');choice.type='button';choice.innerHTML=Avatars.svg(avatar);choice.setAttribute('aria-label',Avatars.name(avatar));
   if(avatar===p.avatar)choice.setAttribute('aria-current','true');
   choice.addEventListener('click',()=>{
    // A picture whose animal name another player has is refused with a shake.
    try{if(avatar!==p.avatar)profiles.setAvatar(p.id,avatar);}
    catch{refuse(choice);return;}
    renderPlayer();renderPlayers();
   });
  }
  iconButton(element(playerDialog,'div','icon-actions'),'cancel','Cancel',()=>renderPlayers(),'cancel-player');
  (grid.querySelector('.avatar-choice[aria-current]')||grid.querySelector('.avatar-choice'))?.focus();
 }
 function confirmRemovePlayer(p){
  playerDialog.replaceChildren();
  const picture=element(playerDialog,'div','remove-picture');playerFace(picture,p.id);element(picture,'span','remove-symbol').innerHTML=icon('trash');
  const actions=element(playerDialog,'div','icon-actions');
  const cancel=iconButton(actions,'cancel','Cancel',()=>renderPlayers(),'cancel-player');
  const confirm=iconButton(actions,'trash','Remove '+p.name,async()=>{
   if(playerBusy)return;playerBusy=true;for(const b of playerDialog.querySelectorAll('button'))b.disabled=true;
   try{await profiles.remove(p.id);try{profiles.storageFor(p.id).removeItem(oldFavorites);}catch{}}
   catch{playerBusy=false;if(disposed)return;for(const b of playerDialog.querySelectorAll('button'))b.disabled=false;refuse(confirm);cancel.focus();return;}
   playerBusy=false;if(disposed)return;
   if(profiles.list().some(x=>x.id===profile))renderPlayer();else usePlayer(profiles.current());
   renderPlayers();
  },'remove-confirm');cancel.focus();
 }
 // Naming: a text field everywhere; on the handheld, which has only a controller, Cubby's
 // shared on-screen keyboard (keyboard.js, the same one the Wi-Fi password uses) types it.
 // ✓ stays dim until the name is one this player can have; trying anyway shakes the field.
 // One name entry for adults and children: a face, the field, and ✕ ✓. Keys come from
 // Cubby's shared on-screen keyboard (keyboard.js, as the Wi-Fi password uses) wherever
 // there may be no keyboard: the handheld, and a child's +. ✓ stays dim until the name
 // is one the player can have; trying anyway shakes the field red. No words.
 function nameEntry(parent,{avatar,value,keys,problem,save,cancel}){
  const entry=element(parent,'div','name-entry');element(entry,'span','player-face').innerHTML=faceArt(avatar,Avatars);
  const field=element(entry,'input','player-name-field');
  field.type='text';field.value=value;field.maxLength=win.HandheldProfiles.NAME_LENGTH;field.setAttribute('aria-label','Name');field.autocomplete='off';field.spellcheck=false;
  let ok=false,saveKey=null,busy=false;
  // A red outline marks a name that can't be used; an empty field is just unfinished.
  function check(){ok=!problem(field.value);field.classList.toggle('invalid',!ok&&!!field.value.trim());if(saveKey)saveKey.disabled=!ok;}
  async function attempt(){if(busy)return;check();if(!ok){field.classList.add('invalid');refuse(field);return;}busy=true;const done=await save(field.value);busy=false;if(!done)refuse(field);}
  // Typed keys belong to the field, not to the hub's controls.
  for(const type of ['keydown','keyup'])field.addEventListener(type,event=>{event.stopPropagation();if(type==='keydown'&&event.key==='Enter')attempt();if(type==='keydown'&&event.key==='Escape')cancel();});
  field.addEventListener('input',check);
  const board=keys&&win.HandheldKeyboard?win.HandheldKeyboard.create({container:element(parent,'div','name-keyboard'),field,layout:'name',capitalizeFirst:true}):null;
  const actions=element(parent,'div','icon-actions');
  iconButton(actions,'cancel','Cancel',cancel,'cancel-player');
  saveKey=iconButton(actions,'check','Save name',attempt,'save-name');check();
  if(board)board.focus();else{field.focus();field.select?.();}
  return {board,save:attempt};
 }
 let nameBoard=null,nameSave=null;
 function renamePlayer(p){
  playerDialog.replaceChildren();
  const entry=nameEntry(playerDialog,{avatar:p.avatar,value:p.name,keys:!!(device||win.CubbyHandheldEmbed),problem:raw=>profiles.nameProblem(p.id,raw),cancel:()=>renderPlayers(),save:name=>{try{profiles.rename(p.id,name);}catch{return false;}renderPlayer();renderPlayers();return true;}});
  nameBoard=entry.board;nameSave=entry.save;
 }
 function openPlayers(){if(adult||!profiles)return;adult=true;playerDialog.replaceChildren();playerDialog.showModal();renderPlayers();}
 playerDialog.addEventListener('cancel',e=>{e.preventDefault();playersBack();});
 // The gear tab shows this keypad instead of settings until it is answered, and
 // locks again on leaving the tab. It is the tab's content, not a modal, so the
 // shoulder buttons and Back still move a wandering child straight on.
 // Only an answered question (or its one-use return from a device page)
 // can enter either menu. A URL alone never selects an unlocked page.
 let settingsPage=null,gateSubmit=null;
 function renderGate(){
  const gate=element(options,'div','settings-gate');gate.setAttribute('role','group');gate.setAttribute('aria-label','Adult check');
  const question=element(gate,'h1','gate-question'),entry=element(gate,'output','gate-entry'),note=element(gate,'p','gate-feedback'),pad=element(gate,'div','gate-pad');note.setAttribute('role','status');
  let current,typed='';
  function ask(){current=challenge();question.textContent=current.text;typed='';entry.textContent='';}
  gateSubmit=()=>{if(!typed)return;if(typed===current.answer){settingsPage='main';gateSubmit=null;renderOptions();focusView();return;}note.textContent='Try again.';ask();};
  for(const key of ['1','2','3','4','5','6','7','8','9','back','0','ok']){
   if(key==='back')button(pad,'backspace','Backspace',()=>{typed=typed.slice(0,-1);entry.textContent=typed;},'gate-erase');
   else if(key==='ok')button(pad,'check','Submit answer',()=>gateSubmit(),'gate-submit');
   else{const digit=element(pad,'button');digit.type='button';digit.textContent=key;digit.addEventListener('click',()=>{if(typed.length<2){typed+=key;entry.textContent=typed;note.textContent='';}});}
  }
  ask();
 }
 // A worded page is a separate document, so one marker carries the answered gate
 // back to it. It is spent on the next load whatever that load turns out to be.
 const settingsReturn='cubby:settings-return';
 function openSetting(href){
  try{session.setItem(settingsReturn,href);}catch{}
  win.location.href=href;
 }
 function returningSetting(){
  try{
   const href=session.getItem(settingsReturn);
   session.removeItem(settingsReturn);
   if(href&&win.location?.hash==='#options')return devicePages.find(page=>page.href===href);
  }catch{}
 }

 const views=['library','store','options'],tabs={};let pendingTabFocus=null;for(const name of views)tabs[name]=button(nav,name,name,()=>activateView(name),'view-tab');
 function show(view,initial=false){if(adult)return;if(view!=='options')settingsPage=null;pendingTabFocus=null;if(!initial)initialViewPending=false;retirePreview();state.show(view);tabs[view].setAttribute('aria-current','page');nav.style.setProperty('--active',views.indexOf(view));Object.keys(tabs).filter(x=>x!==view).forEach(x=>tabs[x].removeAttribute('aria-current'));body.hidden=view==='options';options.hidden=view!=='options';detail.hidden=true;body.classList.remove('has-detail');if(view==='options')renderOptions();else renderGrid();}
 // Activating a tab enters its content; merely navigating across tabs does not.
 function selectedCard(){const card=cardsById.get(state.detail?.id);return card&&!card.disabled?card:selectableCards[0];}
 function focusView(){if(state.view==='store'&&!state.detail&&body.classList.contains('all-owned'))return;(state.view==='options'?options.querySelector('button:not(:disabled)'):selectedCard()||shelf.querySelector('.retry-starter'))?.focus();}
 function activateView(view,initial=false){if(adult)return;show(view,initial);tabs[view].focus();focusView();if(loading[view])pendingTabFocus=view;}
 // The Store tab turns a small arrow while anything is still coming, so a child back in the Library knows.
 function showDownloads(){const active=Object.entries(installStates).some(([id,s])=>installBusy.includes(s?.phase)&&!library.some(game=>game.id===id));tabs.store.classList.toggle('has-downloads',active);}
 function finishTabFocus(view){if(pendingTabFocus!==view)return;pendingTabFocus=null;if(state.view===view&&doc.activeElement===tabs[view])focusView();}
 function primaryAction(){return detail.querySelector('.download-game:not(:disabled)');}
 // Library: one press on a game plays it. Its preview already follows the selection.
 function playCard(card){const game=gamesById.get(card.dataset.gameId);if(!game)return;preview(game);launch(game.id);}
 let previewTimer=null,startPreview=null,releasePreview=null;
 function pausePreview(){win.clearTimeout(previewTimer);previewTimer=null;detail.querySelector('video')?.pause();}
 function retirePreview(){pausePreview();startPreview=null;releasePreview?.();releasePreview=null;}
 function queuePreview(){
  win.clearTimeout(previewTimer);
  // Leave room beyond the 180ms gamepad repeat plus its next animation frame.
  // During initial cold page boot on handhelds, let shelf input and immediate game launch settle before spinning up GStreamer.
  const coldBoot=device&&typeof win.performance?.now==='function'&&win.performance.now()<4800;
  if(device)previewTimer=win.setTimeout(()=>{previewTimer=null;if(!disposed&&!detail.hidden)startPreview?.();},coldBoot?4800:280);
  else startPreview?.();
 }
 function entries(){return state.view==='store'?catalog:library;}
 function ownedInStore(id){return state.view==='store'&&library.some(x=>x.id===id);}
 function badgeFor(id){return ownedInStore(id)?icon('check'):'';}
 function setBadge(badge,id){const kind=ownedInStore(id)?'installed':'';if(badge.dataset.kind===kind)return false;badge.innerHTML=badgeFor(id);badge.dataset.kind=kind;return true;}
 // A Store game already in the Library stays checked and dimmed. It can still be selected: the Store is where its Uninstall lives.
 function setOwned(card){const id=card.dataset.gameId,owned=ownedInStore(id),changed=card.classList.contains('is-owned')!==owned;card.disabled=false;card.classList.toggle('is-owned',owned);const download=setDownload(card,owned),kind=card.dataset.download;card.setAttribute('aria-label',owned?'In library':kind==='queued'?'Waiting to download':kind==='downloading'?'Downloading game':kind==='failed'?'Download failed; preview game':'Preview game');const badge=card.querySelector('.card-badge');return (badge&&setBadge(badge,id))||changed||download;}
 // Every Store card carries its own download, so a child who moves on still sees each
 // one: a clock while it waits its turn, a turning ring and filling bar while it comes.
 function setDownload(card,owned){
  const status=state.view==='store'&&!owned?installStates[card.dataset.gameId]:null,phase=status?.phase;
  const kind=phase==='queued'?'queued':installBusy.includes(phase)?'downloading':phase==='error'?'failed':'';
  const share=kind==='downloading'&&status.total>0?Math.max(0,Math.min(100,Math.round(100*(status.received||0)/status.total))):null;
  const stamp=kind+':'+share;if((card.dataset.downloadStamp||':null')===stamp)return false;card.dataset.downloadStamp=stamp;
  let box=card.querySelector('.card-download');
  if(kind)card.dataset.download=kind;else delete card.dataset.download;
  card.classList.toggle('is-downloading',!!kind&&kind!=='failed');
  if(!kind){box?.remove();return true;}
  if(!box){box=element(card,'span','card-download');box.setAttribute('aria-hidden','true');}
  if(box.dataset.kind!==kind){box.dataset.kind=kind;box.replaceChildren();const glyph=element(box,'span','card-download-glyph'+(kind==='downloading'?' loading':''));glyph.innerHTML=icon(kind==='queued'?'clock':kind==='failed'?'retry':'loading');if(kind==='downloading')element(element(box,'span','card-download-bar'),'i');}
  const bar=box.querySelector('.card-download-bar');
  if(bar){bar.classList.toggle('is-unknown',share===null);const fill=bar.querySelector('i');if(fill)fill.style.width=share===null?'':share+'%';}
  return true;
 }
 function mediaURL(game,kind){return device&&typeof game?.media?.[kind]?.url==='string'?game.media[kind].url:game?.[kind==='attract'?'attract':'artwork']||'';}
 function artwork(image,game,kind='artwork'){
  const url=mediaURL(game,kind),original=game?.artwork||'';
  if(image.dataset.mediaSource===url)return;
  image.dataset.mediaSource=url;delete image.dataset.mediaFallback;
  if(url&&url!==original)image.dataset.mediaFallback=original;
  if(!image.dataset.mediaListener){watchArt(image);image.dataset.mediaListener='1';}
  if(url){image.src=url;artWaiting(image);}else{image.removeAttribute('src');artState(image,null);}
 }
 // Circular shelf copies clone content, not DOM listeners. A card's own picture is heard twice; the event is marked once.
 shelf.addEventListener('error',event=>{if(event.target.tagName==='IMG')artFailed(event.target,event);},true);
 shelf.addEventListener('load',event=>{if(event.target.tagName==='IMG')artLoaded(event.target,event);},true);
 // The hero always shows a game: the open preview, or a resting cover that invites a pick below.
 function feature(game){featured=game||null;const art=mediaURL(game,'artwork');artwork(restArt,game);backdrop.style.backgroundImage=art?'url("'+art.replace(/["\\]/g,'\\$&')+'")':'';markSelection();}
 // Visual copies make native touch/trackpad scrolling circular. Only the middle
 // row contains buttons, so each game still has exactly one accessible control.
 let shelfCycle=0,shelfStart=0,hoverPreview=false,markedCard=null;
 let cards=[],selectableCards=[],cardsById=new Map(),cardIndexes=new Map(),gamesById=new Map(),copiesById=new Map(),shelfGeometry=new Map();
 function indexShelf(){
  selectableCards=cards.filter(card=>!card.disabled);cardIndexes=new Map(selectableCards.map((card,index)=>[card,index]));
 }
 function copyClass(card){return card.className.replace('game-card','shelf-copy').replace('is-selected','is-copy-selected');}
 // Content only changes on a rebuild, picture refresh or ownership
 // update. Selection changes classes on the old/new nodes, never their markup.
 function syncShelfCopies(changed=cards){
  for(const card of changed)for(const copy of copiesById.get(card.dataset.gameId)||[]){
   copy.replaceChildren(...Array.from(card.children,child=>child.cloneNode(true)));copy.className=copyClass(card);if(card.dataset.cover)copy.dataset.cover=card.dataset.cover;else delete copy.dataset.cover;
  }
 }
 function layoutShelf(){
  for(const copies of copiesById.values())for(const copy of copies)copy.remove();
  copiesById=new Map();shelfGeometry=new Map();shelfCycle=0;shelfStart=0;shelf.classList.remove('is-looping','is-slotted');shelf.style.removeProperty('gap');
  const width=shelf.clientWidth;if(!width||!cards.length)return;
  const first=cards[0],last=cards[cards.length-1],style=win.getComputedStyle(shelf),padding=parseFloat(style.paddingLeft)+parseFloat(style.paddingRight);
  if(cards.length>1&&last.offsetLeft+last.offsetWidth-first.offsetLeft>width-padding){
   shelf.classList.add('is-looping');
   function copyOf(card){
    const copy=doc.createElement('div');copy.className='shelf-copy';copy.dataset.gameId=card.dataset.gameId;copy.setAttribute('aria-hidden','true');
    copy.addEventListener('click',()=>{if(!card.disabled){preview(gamesById.get(card.dataset.gameId));card.focus({preventScroll:true});revealCard(card);}});
    copy.addEventListener('pointermove',e=>{if(e.pointerType!=='touch'&&!card.disabled)previewHovered(gamesById.get(card.dataset.gameId));});
    const copies=copiesById.get(card.dataset.gameId)||[];copies.push(copy);copiesById.set(card.dataset.gameId,copies);return copy;
   }
   const before=doc.createDocumentFragment();for(const card of cards)before.appendChild(copyOf(card));shelf.insertBefore(before,first);
   for(const card of cards)shelf.appendChild(copyOf(card));
   syncShelfCopies();
   // The selected game always sits in the middle slot. Pick the gap that also leaves
   // artwork, not empty space, at both edges, so nothing has to shift to cover them.
   const cardWidth=first.offsetWidth,gap=Math.round(parseFloat(style.columnGap)||0);
   const reach=width/2-cardWidth/2,fits=g=>{const r=((-reach)%(cardWidth+g)+(cardWidth+g))%(cardWidth+g);return r>12&&r<cardWidth-12;};
   if(!fits(gap))for(let step=1;step<=12;step++){const g=[gap+step,gap-step].find(g=>g>=8&&fits(g));if(g!==undefined){shelf.style.gap=g+'px';break;}}
   shelfCycle=first.offsetLeft-copiesById.get(first.dataset.gameId)[0].offsetLeft;
  }else shelf.classList.add('is-slotted');
  // Read layout together once after a structural/size change. All following
  // selection and native scroll events use these scroll-space coordinates.
  const positions=cards.map(card=>({card,left:card.offsetLeft,width:card.offsetWidth})),firstLeft=positions[0].left,pitch=shelfCycle/cards.length;
  if(shelfCycle)shelfStart=firstLeft+positions[0].width/2-width/2-pitch/2;
  for(const position of positions){
   const target=position.left+position.width/2-width/2;
   shelfGeometry.set(position.card,{left:position.left,right:position.left+position.width,viewportWidth:width,target});
  }
 }
 function shelfPosition(x){return shelfCycle&&(x<shelfStart-1||x>=shelfStart+shelfCycle)?shelfStart+((x-shelfStart)%shelfCycle+shelfCycle)%shelfCycle:x;}
 function normalizeShelf(){
  if(!shelfCycle)return;
  const x=shelf.scrollLeft,target=shelfPosition(x);if(x!==target)shelf.scrollLeft=target;
 }
 shelf.addEventListener('scroll',normalizeShelf,{passive:true});
 function revealCard(card){
  const geometry=shelfGeometry.get(card);if(!geometry)return;
  // The middle slot holds the selection; the games move through it, the slot does not.
  shelf.scrollLeft=shelfCycle?shelfPosition(geometry.target):geometry.target;
 }
 function resizeShelf(){if(disposed)return;layoutShelf();const card=selectedCard();if(card)revealCard(card);}
 win.addEventListener('resize',resizeShelf);
 // Also cover container/CSS size changes without a window resize. Artwork and
 // badges have fixed-size boxes; observing the real cards covers style changes.
 const shelfObserver=win.ResizeObserver?new win.ResizeObserver(resizeShelf):null;
 shelfObserver?.observe(shelf);
 function markSelection(){
  const id=detail.hidden?(state.view==='library'?featured?.id:null):state.detail?.id,card=cardsById.get(id)||null;
  shelf.classList.toggle('has-selection',!!id);
  if(card!==markedCard){
   for(const [node,selected] of [[markedCard,false],[card,true]])if(node){node.classList.toggle('is-selected',selected);for(const copy of copiesById.get(node.dataset.gameId)||[])copy.classList.toggle('is-copy-selected',selected);}
   markedCard=card;
  }
  if(card&&!hoverPreview)revealCard(card);
 }
 function updateStarterProgress(box){
  let progress=box.querySelector('.install-progress');
  if(state.view!=='library'||!starterGame||!starterPending){progress?.remove();return;}
  if(!progress){progress=element(box,'progress','install-progress');progress.setAttribute('aria-label','Download progress');}
  const job=installStates[starterCurrent];if(job?.total){progress.max=job.total;progress.value=job.received||0;}else progress.removeAttribute('value');
 }
 function renderGrid(){
 const status=loading[state.view]?'loading':failed[state.view]?'error':!entries().length?'empty':'',previous=shelf.querySelector('.shelf-status');
 // Download events and catalog refreshes must not remount the spinner/dots:
 // replacing their nodes restarts the CSS animations before a full rotation.
 if(status==='loading'&&previous?.classList.contains('loading')&&previous.dataset.view===state.view){updateStarterProgress(previous);return;}
 shelfObserver?.disconnect();shelfObserver?.observe(shelf);cards=[];selectableCards=[];cardsById=new Map();cardIndexes=new Map();gamesById=new Map(entries().map(game=>[game.id,game]));copiesById=new Map();shelfGeometry=new Map();markedCard=null;shelfCycle=0;shelf.classList.remove('is-looping');shelf.replaceChildren();body.classList.toggle('is-status',!!status);
 const store=state.view==='store',offer=store?catalog.find(g=>!ownedInStore(g.id)):null;body.classList.toggle('all-owned',store&&!status&&!offer);
 if(status){hideDetail();const box=element(shelf,'div','shelf-status '+status);box.dataset.view=state.view;box.setAttribute('role','status');box.setAttribute('aria-label',status==='loading'?'Loading':status==='error'?'Unable to load games':'No games');box.innerHTML='<span class="status-art">'+icon(status)+'</span>'+(status==='loading'?'<span class="status-dots"><i></i><i></i><i></i></span>':'');if(state.view==='library'&&starterGame){
  updateStarterProgress(box);
  if(starterFailed&&!starterPending)button(box,'retry','Retry download',()=>loadStarterLibrary(),'retry-starter');
 }
 feature(null);return;}
 for(const game of store?[...catalog].sort((a,b)=>ownedInStore(a.id)-ownedInStore(b.id)):entries()){
 const card=button(shelf,'play','Preview game',()=>{if(state.view==='library')playCard(card);else preview(gamesById.get(game.id));},'game-card');card.dataset.gameId=game.id;cards.push(card);cardsById.set(game.id,card);shelfObserver?.observe(card);card.replaceChildren();const image=element(card,'img');artwork(image,game,'thumbnail');image.alt='';
 element(card,'span','card-badge');setOwned(card);
 // Scrolling can move cards under a stationary cursor and fire pointerenter.
 // Only actual pointer movement may override the keyboard/gamepad selection.
 card.addEventListener('pointermove',e=>{if(e.pointerType!=='touch')previewHovered(gamesById.get(game.id));});card.addEventListener('focus',()=>{if(state.detail?.id===game.id&&!detail.hidden)revealCard(card);else preview(gamesById.get(game.id));});
 }
 if(state.view==='library'&&starterFailed&&!starterPending)button(shelf,'retry','Retry download',()=>loadStarterLibrary(),'retry-starter');
 indexShelf();layoutShelf();
 // Library always starts with a selection and keeps it through refreshes.
 const keep=entries().find(g=>g.id===(state.detail?.id||(state.view==='library'?returningGame:null)||featured?.id));
 if(state.view==='library'){returningGame=null;preview(keep||entries().find(g=>g.id===starterGame)||entries()[0]);markSelection();return;}
 // Store keeps a valid offer or opens its first; with none left it rests on a covered check.
 if(store&&!state.detail){if(offer)preview(keep&&!ownedInStore(keep.id)?keep:offer);else{hideDetail();feature(entries()[0]);}return;}
 feature(keep||entries()[0]);}
 function previewHovered(game){hoverPreview=true;try{preview(game);}finally{hoverPreview=false;}}
 let previewShell=null;
 function ensurePreviewShell(){
  if(previewShell)return previewShell;
  const stage=element(detail,'div','stage');const close=button(stage,'back','Return to games',()=>returnToGames(),'detail-close');
  const poster=element(stage,'img');poster.alt='';artwork(poster,null);
  // The image is reused; an error must update only today's video, never one
  // retained by an earlier selection's closure.
  poster.addEventListener('error',()=>{const video=stage.querySelector('video');if(video)video.poster=poster.src;});
  const actions=element(detail,'div','detail-actions');
  return previewShell={stage,poster,actions,close};
 }
 function preview(game){if(!game||state.detail?.id===game.id&&!detail.hidden)return;retirePreview();state.select(game);detail.hidden=false;body.classList.add('has-detail');
 const {stage,poster,actions,close}=ensurePreviewShell();
 // In the Library the picture is all there is: A or a tap on the cover plays, so there is nothing to press here.
 const plain=state.view==='library';detail.classList.toggle('is-plain',plain);actions.hidden=close.hidden=plain;stage.querySelector('video')?.remove();
 poster.className=game.attract?'preview-poster':'preview-media';artwork(poster,game);
 if(game.attract){
  // Device browsing only prepares this closure. Even an unloaded video/poster
  // asks WebKit to set up media resources, so create it only after settling.
  startPreview=()=>{
  if(disposed||detail.hidden||state.detail?.id!==game.id)return;
  const media=doc.createElement('video');media.className='preview-media';
  // Native video posters can disappear before the decoder presents a frame.
  // Keep a real image underneath instead, including while a trailer reloads.
  media.classList.add('preview-video');media.poster=poster.src;media.autoplay=!device;media.muted=true;media.playsInline=true;media.setAttribute('playsinline','');
  let generation=0,active=true,frame=null,trailer=mediaURL(game,'attract');
  const cancelFrame=()=>{if(frame!==null){if(media.requestVideoFrameCallback)media.cancelVideoFrameCallback?.(frame);else win.cancelAnimationFrame?.(frame);frame=null;}};
  const cover=()=>{generation++;cancelFrame();media.style.opacity='0';};
  const play=()=>{if(active&&!disposed&&!detail.hidden&&detail.querySelector('video')===media)media.play().catch(()=>{if(active)cover();});};
  const playing=()=>{
   if(!active)return;
   cancelFrame();const current=generation,reveal=()=>{frame=null;if(active&&current===generation&&media.readyState>=2)media.style.opacity='1';};
   if(media.requestVideoFrameCallback)frame=media.requestVideoFrameCallback(reveal);
   else if(win.requestAnimationFrame)frame=win.requestAnimationFrame(reveal);
   else reveal();
  };
  const ended=()=>{if(active){cover();media.load();play();}};
  const error=()=>{if(!active)return;if(trailer!==game.attract){trailer=game.attract;cover();media.src=trailer;play();}else{release();media.remove();}};
  const release=()=>{
   if(!active)return;active=false;cover();
   for(const [name,listener] of [['loadstart',cover],['playing',playing],['ended',ended],['error',error]])media.removeEventListener(name,listener);
   // Pause alone retains the media resource; a retired preview must release it.
   media.autoplay=false;media.pause();media.removeAttribute('src');media.load();
  };
  releasePreview=release;
  cover();for(const [name,listener] of [['loadstart',cover],['playing',playing],['ended',ended],['error',error]])media.addEventListener(name,listener);
  stage.appendChild(media);
  // Paint the cover and controls immediately. Rapid device browsing never opens
  // trailers that will be discarded on the next controller repeat.
  startPreview=()=>{if(!active||detail.querySelector('video')!==media)return;if(!media.getAttribute('src')){trailer=mediaURL(state.detail?.id===game.id?state.detail:game,'attract');media.src=trailer;}play();};
  startPreview();
  };
  queuePreview();
 }
 feature(game);
 refreshOwnership(false);
 }
 // Update ownership in place: asynchronous Library discovery must not restart the
 // Store trailer or steal focus from its back control.
 function refreshOwnership(shelfChanged=true){
 if(shelfChanged){const changed=cards.filter(card=>setOwned(card));if(changed.length){indexShelf();syncShelfCopies(changed);}}
 if(detail.hidden||!state.detail)return;
 const actions=previewShell?.actions,installed=library.find(x=>x.id===state.detail.id);if(!actions)return;
 const storeOwned=state.view==='store'&&!!installed;detail.classList.toggle('is-owned',storeOwned);
 // A Library game only plays, from its cover; removing it is a grown-up job from the Store.
 if(state.view==='library')return;
 if(storeOwned){for(const selector of ['.download-game','.install-progress','.not-installed'])actions.querySelector(selector)?.remove();if(platform.capabilities?.uninstall&&!actions.querySelector('.uninstall-game'))button(actions,'trash','Uninstall game',()=>{const game=library.find(game=>game.id===state.detail?.id);if(game)openUninstall(game);},'uninstall-game');const remove=actions.querySelector('.uninstall-game'),phase=installStates[installed.id]?.phase;if(remove)remove.disabled=launchBusy||uninstallBusy||[...installBusy,'uninstalling'].includes(phase);}
 else if(platform.capabilities?.install&&state.detail.manifest_url){
  actions.querySelector('.uninstall-game')?.remove();
  actions.querySelector('.not-installed')?.remove();
  let download=actions.querySelector('.download-game');
  if(!download)download=button(actions,'down','Download game',()=>installGame(state.detail.id),'download-game');
  const status=installStates[state.detail.id],busy=status&&installBusy.includes(status.phase),waiting=status?.phase==='queued';
  // Waiting behind another download shows a clock, not a spinner: nothing is moving yet.
  const glyph=status?.phase==='error'?'retry':waiting?'clock':busy?'loading':'down';
  // Keep the same SVG through progress events so its rotation never restarts.
  if(download.dataset.glyph!==glyph){download.innerHTML=icon(glyph);download.dataset.glyph=glyph;}
  download.disabled=!!busy;download.classList.toggle('loading',!!busy&&!waiting);download.classList.toggle('waiting',waiting);download.setAttribute('aria-label',status?.phase==='error'?'Retry download':waiting?'Waiting to download':busy?'Downloading game':'Download game');
  let progress=actions.querySelector('.install-progress');if(!progress){progress=element(actions,'progress','install-progress');progress.setAttribute('aria-label','Download progress');}
  progress.hidden=!busy||waiting;if(status?.total){progress.max=status.total;progress.value=status.received||0;}else progress.removeAttribute('value');
 }
 else{for(const selector of ['.uninstall-game','.download-game','.install-progress'])actions.querySelector(selector)?.remove();if(!actions.querySelector('.not-installed')){const status=element(actions,'span','not-installed');status.setAttribute('aria-label','Not installed; adult installation required');status.innerHTML=icon('down');}}
 }
 // Owned games can't stay selected in the Store. A download the child just finished
 // hands off to its Library card; otherwise the selection moves to the next offer.
 function settleStore(before=[]){if(!state.detail||!ownedInStore(state.detail.id))return;if(requested.has(state.detail.id)){requested.delete(state.detail.id);activateView('library');}
 // An adult may pick an owned game to uninstall it; only a game that just turned out owned moves on.
 else if(!before.some(x=>x.id===state.detail.id)){const active=doc.activeElement,restore=active?.classList.contains('game-card')||!!active?.closest('.detail');hideDetail();renderGrid();if(restore)(selectedCard()||tabs.store).focus();}}
 async function refreshLibrary(){const generation=profileLoad;try{const entries=await platform.library();if(disposed||generation!==profileLoad)return;const changed=JSON.stringify(entries)!==JSON.stringify(library),withoutMedia=items=>JSON.stringify(items.map(({media,...game})=>game)),mediaOnly=withoutMedia(entries)===withoutMedia(library),before=library;library=entries;settleStore(before);if(changed&&state.view==='library'){
  if(mediaOnly){
   // A refreshed feed can supply derivatives for an already installed release.
   // Upgrade pictures in place; never reset focus or restart a playing trailer.
   gamesById=new Map(library.map(game=>[game.id,game]));const changed=[];for(const card of cards){const game=gamesById.get(card.dataset.gameId),image=card.querySelector('img');if(game&&image.dataset.mediaSource!==mediaURL(game,'thumbnail')){artwork(image,game,'thumbnail');changed.push(card);}}
   const game=library.find(game=>game.id===state.detail?.id);if(game){state.detail=game;const poster=previewShell?.poster;if(poster)artwork(poster,game);const video=detail.querySelector('video');if(video)video.poster=mediaURL(game,'artwork');feature(game);}syncShelfCopies(changed);
  }else{const focusedId=doc.activeElement?.classList.contains('game-card')?doc.activeElement.dataset.gameId:null;renderGrid();if(focusedId)(selectedCard()||tabs.library).focus();}
 }refreshOwnership();}catch{/* Keep the installed library usable on a failed refresh. */}}
 function reloadPlayerGames(){
  const generation=++profileLoad;library=[];catalog=[];starterPending=starterRunning;requested.clear();returningGame=null;hideDetail();initialViewPending=false;loading.library=loading.store=true;failed.library=failed.store=false;catalogChecking=null;if(state.view!=='options')renderGrid();
  for(const [view,request] of [['library',platform.library()],['store',platform.catalog()]])request.then(entries=>{
   if(disposed||generation!==profileLoad)return;
   if(view==='library')library=entries;else catalog=entries;
   loading[view]=false;if(state.view===view)renderGrid();refreshOwnership();
   if(device&&!loading.library&&!loading.store&&catalog.some(game=>game.media))refreshLibrary();
  }).catch(()=>{if(disposed||generation!==profileLoad)return;loading[view]=false;failed[view]=true;if(state.view===view)renderGrid();});
 }
 let catalogChecking=null;
 function refreshCatalog(options={}){
  if(disposed||loading.store)return Promise.resolve();
  if(catalogChecking)return catalogChecking;
  const generation=profileLoad;
  const pending=(async()=>{
   try{
    const entries=await platform.catalog(options);if(disposed||generation!==profileLoad||options.signal?.aborted)return;
    const changed=failed.store||JSON.stringify(entries)!==JSON.stringify(catalog);catalog=entries;failed.store=false;
    if(changed&&device&&catalog.some(game=>game.media))await refreshLibrary();
    if(!changed||state.view!=='store')return;
    const active=doc.activeElement,focusedId=active?.classList.contains('game-card')?active.dataset.gameId:null;
    const removed=state.detail&&!catalog.some(game=>game.id===state.detail.id);
    const detailFocused=!!active?.closest('.detail');
    if(removed)hideDetail();else if(state.detail)state.detail=catalog.find(game=>game.id===state.detail.id);
    renderGrid();refreshOwnership();
    if(focusedId)(selectedCard()||tabs.store).focus();
    else if(removed&&detailFocused)(selectedCard()||tabs.store).focus();
   }catch{/* Keep the existing shelf usable until the next poll succeeds. */}
  })().finally(()=>{if(catalogChecking===pending)catalogChecking=null;});catalogChecking=pending;return pending;
 }
 const stopCatalog=startCatalogChecks(win,refreshCatalog);
 // A download waits its turn behind any update sweep, so the host may not know about it
 // for a while. Until it does, its polled states must not wipe the busy ring the press showed.
 // Hosts run one package job at a time, so further downloads wait here in order, each
 // showing a clock until its turn. A stale failed state from the host must not hide
 // that a fresh request is waiting; once a job starts, the host's word is final.
 const requestedInstalls=new Set(),installQueue=[];let installWorker=null;
 function withRequested(states){states={...states};const waiting=new Set(installQueue.map(job=>job.id));for(const id of requestedInstalls){if(waiting.has(id))states[id]={phase:'queued'};else states[id]??={phase:'checking'};}return states;}
 function installChanged(){refreshOwnership();showDownloads();}
 function installGame(id){
  if(disposed||requestedInstalls.has(id))return Promise.resolve();
  requested.add(id);requestedInstalls.add(id);installStates={...installStates,[id]:{phase:'queued'}};
  const done=new Promise(resolve=>installQueue.push({id,resolve}));installChanged();
  installWorker??=runInstalls();return done;
 }
 async function runInstalls(){
  try{while(installQueue.length&&!disposed){
   const {id,resolve}=installQueue[0];
   try{await gameUpdates.idle();installQueue.shift();if(disposed)break;installStates={...installStates,[id]:{phase:'checking'}};installChanged();await platform.install(id);requestedInstalls.delete(id);await refreshLibrary();showDownloads();}
   catch{if(installQueue[0]?.id===id)installQueue.shift();requestedInstalls.delete(id);requested.delete(id);installStates={...installStates,[id]:{phase:'error'}};installChanged();}
   resolve();
  }}finally{installWorker=null;}
 }
 const unsubscribeInstall=platform.onInstallState?.(states=>{if(disposed)return;noteVersions(states);states=withRequested(states);const installedChanged=Object.entries(states).some(([id,s])=>s.phase==='installed'&&(installStates[id]?.phase!=='installed'||installStates[id]?.version!==s.version));installStates=states;installChanged();if(starterPending&&state.view==='library')renderGrid();if(installedChanged&&!starterPending)refreshLibrary();});
 platform.installStatus?.().then(states=>{if(!disposed){noteVersions(states);installStates=withRequested(states);installChanged();}}).catch(()=>{});
 const gameUpdates=startGameUpdates(win,platform);
 function hideDetail(){retirePreview();detail.replaceChildren();previewShell=null;state.detail=null;detail.hidden=true;body.classList.remove('has-detail');markSelection();}
 // Back changes focus, not selection: a populated shelf always has usable actions.
 function returnToGames(toTab=false){const card=cardsById.get(state.detail?.id);(toTab?tabs[state.view]:card||tabs[state.view]).focus();}
 const devicePages=(platform.settings||[]).filter(page=>!page.href?.startsWith('#adult-'));
 function openAdvanced(){
  if(settingsPage!=='main')return;
  settingsPage='advanced';renderOptions();focusView();
 }
 function backToSettings(){
  if(settingsPage!=='advanced')return;
  settingsPage='main';renderOptions();options.querySelector('.advanced-settings')?.focus();
 }
 function renderOptions(){
  options.replaceChildren();gateSubmit=null;
  if(!settingsPage){renderGate();return;}
  const advanced=settingsPage==='advanced',feeds=platform.feedConfig&&platform.setFeedConfig;
  element(options,'h1','settings-title').textContent=advanced?'Advanced':'Settings';
  const tiles=element(options,'div','settings-tiles'+(advanced?' advanced-tiles':''));
  function tile(name,label,fn,cls='',caption){
   return labeledButton(tiles,name,label,fn,cls?'settings-tile '+cls:'settings-tile',caption);
  }
  function deviceTiles(afterFeeds){
   for(const entry of devicePages){
    if(!!entry.advanced!==advanced||!!entry.afterFeeds!==afterFeeds)continue;
    const control=tile(entry.icon,entry.label,()=>openSetting(entry.href),'',entry.caption);
    if(entry.notice)control.dataset.notice='';
   }
  }
  // Visual order is also DOM and default focus order. Never start on power or exit.
  deviceTiles(false);
  if(!advanced){
   if(profiles)tile('players','Players',openPlayers,'manage-players');
   if(feeds)tile('store','Game feeds',openFeeds,'manage-feeds');
  }
  deviceTiles(true);
  if(advanced){
   if(calibration)tile('controller','Adult controller setup',openController,'controller-settings','Controller setup');
   tile('trash','Game saves',openSaveManagement,'manage-saves');
   tile('back','Back',backToSettings,'back-settings');
  }else{
   if(link){tile('phone','Parent app',openPhones,'manage-link');phoneNotice();}
   tile('options','Advanced',openAdvanced,'advanced-settings');
   if(platform.capabilities.power)tile('quit','Power',openPowerMenu,'power-menu');
   if(platform.capabilities.quit)tile('quit','Quit application',openQuit,'quit-app','Quit');
  }
  showNotice();showVersion();
 }
 // A quiet badge for adults: gear tab, then the tile that needs attention.
 let notice=false,noticeTimer=null;
 function showNotice(){for(const target of [tabs.options,options.querySelector('[data-notice]')]){target?.classList.toggle('has-notice',notice);if(notice)target?.setAttribute('aria-description','Update available');else target?.removeAttribute('aria-description');}}
 // The same answer also says which version is here and which is on offer: a paired phone is told, and may ask for it.
 let updateInfo=null;
 async function refreshNotice(){try{const said=await platform.updateAttention();notice=!!said.attention;const before=JSON.stringify(updateInfo);updateInfo=typeof said.installed==='string'?{installed:said.installed.slice(0,40),available:typeof said.available==='string'?said.available.slice(0,40):null,updating:!!said.updating}:null;if(JSON.stringify(updateInfo)!==before)link?.announce?.();}catch{notice=false;}if(!disposed)showNotice();}
 if(platform.updateAttention){refreshNotice();noticeTimer=win.setInterval(refreshNotice,60000);}
 let appVersion='';
 function showVersion(){if(!settingsPage||!appVersion||options.querySelector('.app-version'))return;element(options,'span','app-version').textContent=appVersion;}
 platform.version?.().then(value=>{appVersion=value?.version||'';if(!disposed)showVersion();}).catch(()=>{});
 function stopCapture(){if(cancelCapture){cancelCapture();cancelCapture=null;}}
 function closeAdult(apply){stopCapture();if(draft){if(apply)draft.apply();else draft.cancel();}draft=null;adult=false;dialog.close();tabs.options.focus();}
 function openAdult(){if(adult)return;adult=true;draft=prefs.editKeyboard();dialog.replaceChildren();const heading=element(dialog,'h1');heading.textContent='Adult setup';const instruction=element(dialog,'p','adult-lead');instruction.textContent='Choose a control, then press a key. Changes apply only when saved.';
 const rows=element(dialog,'div','key-rows');const feedback=element(dialog,'p','key-feedback');feedback.setAttribute('role','status');
 function renderRows(){rows.replaceChildren();for(const name of win.HandheldPreferences.BUTTONS){const b=doc.createElement('button');b.type='button';b.dataset.binding=name;const keys=draft.get()[name].join(' / ');element(b,'span','key-name').textContent=name;element(b,'span','key-codes').textContent=keys;b.setAttribute('aria-label',name+' · '+keys);b.addEventListener('click',()=>{stopCapture();feedback.textContent='Press a key for '+name+'. Use Cancel capture to stop.';b.classList.add('capturing');cancelCapture=input.captureKeyboard(code=>{try{draft.setBinding(name,[code]);stopCapture();feedback.textContent='';renderRows();rows.querySelector('[data-binding="'+name+'"]').focus();}catch{feedback.textContent='That key is already assigned. Choose another key or cancel capture.';}});});rows.appendChild(b);}}
 renderRows();const actions=element(dialog,'div','adult-actions');
 for(const [label,fn,cls] of [['Cancel capture',()=>{stopCapture();feedback.textContent='';renderRows();}],['Reset keys',()=>{stopCapture();draft.reset();feedback.textContent='';renderRows();}],['Cancel',()=>closeAdult(false)],['Save',()=>closeAdult(true),'primary']]){const b=element(actions,'button',cls);b.type='button';b.textContent=label;b.addEventListener('click',fn);}
 dialog.showModal();dialog.querySelector('button').focus();}
 dialog.addEventListener('cancel',e=>{e.preventDefault();closeAdult(false);});
 const input=win.HandheldInput.createInput({repeat:true,navigationShoulders:true,onAction:event=>{const a=event.action;if(picking){const nodes=Array.from(picker.querySelectorAll('button')).filter(b=>!b.disabled);
  // In a child's +, Back is ✕; on the name keys a shoulder changes case and Start is ✓.
  const step=picker.querySelector('.kid-cancel,.name-entry');
  if(a==='back'||a==='exit'){if(step)renderFaces();else closePicker();}
  else if(kidBoard&&(a==='nextView'||a==='previousView'))kidBoard.toggleCase();
  else if(kidSave&&a==='pause')kidSave();
  else if(a==='confirm'||a==='pause')(nodes.includes(doc.activeElement)?doc.activeElement:picker.querySelector('.picker-face'))?.click();
  else if(['left','right','up','down'].includes(a))(nearest(nodes,doc.activeElement,a)||nodes[0])?.focus();return;}if(playerDialog.open){if(playerBusy)return;const nodes=Array.from(playerDialog.querySelectorAll('button')).filter(b=>!b.disabled),index=nodes.indexOf(doc.activeElement);
  // Keys are a grid: the D-pad moves across it, a shoulder changes case and Start saves.
  if(nameBoard&&playerDialog.querySelector('.name-keyboard')){if(a==='back'||a==='exit')playersBack();else if(a==='nextView'||a==='previousView')nameBoard.toggleCase();else if(a==='pause')nameSave?.();else if(a==='confirm')doc.activeElement?.click();else if(['left','right','up','down'].includes(a))(nearest(nodes,doc.activeElement,a)||nodes[0])?.focus();return;}
  if(a==='back'||a==='exit')playersBack();else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a))nodes[(index+(['left','up'].includes(a)?-1:1)+nodes.length)%nodes.length]?.focus();return;}if(controllerDialog.open){if(event.source==='gamepad')return;if(a==='back'||a==='exit')closeController();else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a)){const nodes=Array.from(controllerDialog.querySelectorAll('button')).filter(b=>!b.disabled),index=nodes.indexOf(doc.activeElement);nodes[(index+(['left','up'].includes(a)?-1:1)+nodes.length)%nodes.length]?.focus();}return;}if(uninstallDialog.open){if(uninstallBusy)return;const nodes=Array.from(uninstallDialog.querySelectorAll('button')).filter(b=>!b.disabled);if(a==='back'||a==='exit')closeUninstall();else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a)){const index=nodes.indexOf(doc.activeElement);nodes[(index+1)%nodes.length]?.focus();}return;}if(quitDialog.open){if(quitting)return;const nodes=Array.from(quitDialog.querySelectorAll('button'));if(a==='back'||a==='exit')closeQuit();else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a)){const index=nodes.indexOf(doc.activeElement);nodes[(index+1)%nodes.length]?.focus();}return;}if(feedDialog.open){if(feedBusy)return;const nodes=Array.from(feedDialog.querySelectorAll('button,input')).filter(b=>!b.disabled),active=doc.activeElement;if(a==='back'||a==='exit')feedBack();else if(feedBoard&&(a==='nextView'||a==='previousView'))feedBoard.toggleCase();else if(feedSave&&a==='pause')feedSave();else if(a==='confirm'||a==='pause'){if(active?.tagName?.toLowerCase()==='input'){if(feedBoard)feedBoard.focus();else feedSave?.();}else active?.click();}else if(['left','right','up','down'].includes(a))(nearest(nodes,active,a)||nodes[0])?.focus();return;}if(linkDialog.open){if(linkBusy)return;const nodes=Array.from(linkDialog.querySelectorAll('button')).filter(b=>!b.disabled),index=nodes.indexOf(doc.activeElement);if(a==='back'||a==='exit')linkBack();else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a))nodes[(index+(['left','up'].includes(a)?-1:1)+nodes.length)%nodes.length]?.focus();return;}if(saveDialog.open){if(saveBusy)return;const nodes=Array.from(saveDialog.querySelectorAll('button')).filter(b=>!b.disabled),index=nodes.indexOf(doc.activeElement);if(a==='back'||a==='exit')saveBack();else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a))nodes[(index+(['left','up'].includes(a)?-1:1)+nodes.length)%nodes.length]?.focus();return;}if(adult){const nodes=Array.from(dialog.querySelectorAll('button')),index=nodes.indexOf(doc.activeElement);if(a==='back'||a==='exit')closeAdult(false);else if(a==='confirm'||a==='pause')doc.activeElement?.click();else if(['left','right','up','down'].includes(a))nodes[(index+(['left','up'].includes(a)?-1:1)+nodes.length)%nodes.length]?.focus();return;}
 if(a==='exit'||a==='back'){if(settingsPage==='advanced')backToSettings();else if(!detail.hidden)returnToGames(doc.activeElement?.classList.contains('game-card')||doc.activeElement===tabs[state.view]);else activateView('library');return;}
 // Pages change only from the top row: shoulders and Select no longer switch them.
 if(a==='select'||a==='nextView'||a==='previousView')return;
 const padKeys=Array.from(doc.activeElement?.closest?.('.gate-pad')?.querySelectorAll('button')||[]);
 if(padKeys.length){if(a==='pause'){gateSubmit?.();return;}if(['left','right','up','down'].includes(a)){const i=padKeys.indexOf(doc.activeElement),row=i-i%3;if(a==='up'&&i<3)tabs.options.focus();else padKeys[a==='left'?row+(i+2)%3:a==='right'?row+(i+1)%3:a==='up'?i-3:(i+3)%12]?.focus();return;}}
 // The highlighted game is where input starts when nothing in the hub holds focus. A page that
 // embeds the hub and owns the keyboard leaves it that way; A must still play what is highlighted.
 let active=doc.activeElement;
 if((!active||active===doc.body)&&state.view!=='options'&&!(state.view==='store'&&!state.detail&&body.classList.contains('all-owned'))){const card=selectedCard();if(card){card.focus({preventScroll:true});active=card;}}
 if(active?.classList.contains('game-card')&&(a==='left'||a==='right')){
  const i=cardIndexes.get(active);if(i!==undefined){const next=i+(a==='right'?1:-1),index=shelfCycle?(next+selectableCards.length)%selectableCards.length:next;selectableCards[index]?.focus({preventScroll:true});return;}
 }
 if((a==='confirm'||a==='pause')&&cardIndexes.has(active)&&state.view==='library'){playCard(active);return;}
 if((a==='confirm'||a==='pause')&&cardIndexes.has(active)){preview(gamesById.get(active.dataset.gameId));detail.querySelector('.download-game:not(:disabled)')?.focus();return;}
 const nodes=Array.from(host.querySelectorAll('button')).filter(b=>!b.closest('[hidden]')&&!b.closest('dialog')&&!b.disabled);if(!nodes.length)return;
 const index=nodes.indexOf(active);
 if(a==='confirm'||a==='pause'){if(index<0){const first=shelf.querySelector('.game-card:not(:disabled)')||nodes[0];first.focus();}else if(active.classList.contains('game-card')&&state.view==='library')playCard(active);else if(active.classList.contains('game-card')){preview(entries().find(g=>g.id===active.dataset.gameId));detail.querySelector('.download-game:not(:disabled)')?.focus();}else active.click();return;}
 if(['left','right','up','down'].includes(a)){const origin=active?.getBoundingClientRect(),horizontal=a==='left'||a==='right',positive=a==='right'||a==='down';let next;if(origin&&index>=0){const x=origin.left+origin.width/2,y=origin.top+origin.height/2;const inShelf=active.classList.contains('game-card');const candidates=nodes.filter(n=>n!==active&&(!horizontal||!inShelf||n.classList.contains('game-card'))).map(n=>{const r=n.getBoundingClientRect(),dx=r.left+r.width/2-x,dy=r.top+r.height/2-y,primary=horizontal?dx:dy,secondary=horizontal?dy:dx;return {n,primary,score:Math.abs(primary)+Math.abs(secondary)*2};}).filter(c=>positive?c.primary>4:c.primary < -4).sort((a,b)=>a.score-b.score);next=candidates[0]?.n;}if(state.view==='library'&&active?.classList.contains('game-card')&&a==='up')next=tabs.library;else if(state.view!=='options'&&(state.view==='library'||!state.detail)&&a==='down'&&(active?.classList.contains('view-tab')||active===playerButton))next=selectedCard()||next;else if(!detail.hidden){if(a==='up'&&active?.classList.contains('game-card')&&!next?.classList.contains('game-card'))next=primaryAction()||detail.querySelector('.uninstall-game:not(:disabled)')||next;else if(a==='right'&&active?.classList.contains('detail-close'))next=primaryAction()||next;else if(active?.closest('.detail-actions')){if(a==='down'&&!next?.closest('.detail-actions'))next=shelf.querySelector('.game-card.is-selected')||next;else if(a==='left'&&!next?.closest('.detail-actions'))next=detail.querySelector('.detail-close')||next;}}if(!next&&(active?.classList.contains('game-card')||!horizontal&&active?.classList.contains('view-tab')))return;if(a==='up'&&next?.classList.contains('view-tab')&&!active?.classList.contains('view-tab'))next=tabs[state.view];if(!next){const delta=positive?1:-1;next=nodes[(index+delta+nodes.length)%nodes.length];}next.focus();}
 }});
 function dispose(){if(disposed)return;disposed=true;linkWatch?.();stopPhoneNotice?.();win.clearInterval?.(shortcutTimer);shelfObserver?.disconnect();win.clearTimeout(calibrationTimer);win.clearTimeout(rejectTimer);if(controllerDialog.open)calibration?.cancel();stopCatalog();gameUpdates.stop();stopBattery();stopWifi();stopHeadphones();win.clearInterval?.(noticeTimer);win.clearTimeout?.(powerTimer);retirePreview();stopCapture();unsubscribeInstall?.();input.dispose();win.removeEventListener('pagehide',dispose);win.removeEventListener('resize',fitPlayerName);win.removeEventListener('resize',resizeShelf);shelf.removeEventListener?.('scroll',normalizeShelf);win.removeEventListener('hashchange',openSettingsFromHash);win.removeEventListener('blur',pausePreview);win.removeEventListener('focus',resumePreview);}
 function resumePreview(){if(doc.activeElement===doc.body){focusView();win.requestAnimationFrame?.(()=>{if(!disposed&&doc.activeElement===doc.body)focusView();});}if(!detail.hidden&&!uninstallDialog.open)queuePreview();}
 win.addEventListener('pagehide',dispose);
 win.addEventListener('blur',pausePreview);win.addEventListener('focus',resumePreview);
 async function loadStarterLibrary(){
  // Pending starts before this function runs; a separate lock also rejects
  // queued clicks on a Retry control removed by a progress rerender.
  if(starterRunning||disposed)return;
  starterRunning=true;
  const generation=profileLoad;
  try{
  if(state.view==='library'&&state.detail&&!returningGame)returningGame=state.detail.id;
  starterPending=true;starterFailed=false;loading.library=true;failed.library=false;if(state.view==='library')renderGrid();
  try{await gameUpdates.idle();if(disposed||generation!==profileLoad)return;
  for(const id of starterGames){
   starterCurrent=id;
   try{const seeded=await prepareStarter(platform,{id,storage});if(disposed||generation!==profileLoad)return;
    // First preparation selects its first game, but never overrides a return or
    // navigation/selection made while the verified installs were pending.
    if((seeded==='installed'||seeded==='present')&&initialViewPending&&state.view==='library'&&!returningGame&&!state.detail) returningGame=id;
   }
   catch{if(disposed||generation!==profileLoad)return;starterFailed=true;}
  }}catch{if(disposed||generation!==profileLoad)return;starterFailed=true;}
  try{const entries=await platform.library();if(disposed||generation!==profileLoad)return;library=entries;failed.library=starterFailed&&!entries.length;}
  catch{if(disposed||generation!==profileLoad)return;failed.library=true;}
  if(disposed||generation!==profileLoad)return;starterPending=false;loading.library=false;initialViewPending=false;
  if(state.view==='library')renderGrid();refreshOwnership();finishTabFocus('library');
  }finally{
   starterRunning=false;
   // Player changes invalidate this run's view data, not device preparation.
   // Resume only after its install settles, skipping independently marked games.
   if(!disposed&&generation!==profileLoad)loadStarterLibrary();
  }
 }
 if(starterGame)loadStarterLibrary();
 // Only initial discovery may choose Store; explicit navigation always wins.
 const initialProfileLoad=profileLoad;
 for(const [view,request] of [...(!starterGame?[['library',platform.library()]]:[]),['store',platform.catalog()]])request.then(entries=>{if(disposed||initialProfileLoad!==profileLoad)return;if(view==='library')library=entries;else catalog=entries;loading[view]=false;if(device&&!loading.library&&!loading.store&&catalog.some(game=>game.media))refreshLibrary();if(view==='library'&&initialViewPending&&!entries.length){const stayed=doc.activeElement===tabs.library;show('store');if(stayed){tabs.store.focus();focusView();if(loading.store)pendingTabFocus='store';}}else if(state.view===view)renderGrid();if(view==='library'){initialViewPending=false;settleStore();refreshOwnership();}finishTabFocus(view);}).catch(()=>{if(disposed||initialProfileLoad!==profileLoad)return;failed[view]=true;loading[view]=false;if(view==='library')initialViewPending=false;if(state.view===view)renderGrid();finishTabFocus(view);});
 // Adult pages return here so Back lands where the adult left, not on the library.
 function openSettingsFromHash(){if(win.location?.hash!=='#options'||quitDialog.open)return;if(picking)hidePicker();initialViewPending=false;show('options');options.querySelector('button')?.focus();win.history.replaceState(null,'',win.location.pathname);}
 const returning=returningSetting();
 if(returning)settingsPage=returning.advanced?'advanced':'main';
 activateView(win.location?.hash==='#options'?'options':'library',true);
 openSettingsFromHash();
 if(returning)Array.from(options.querySelectorAll('button')).find(b=>b.getAttribute('aria-label')===returning.label)?.focus();
 win.addEventListener('hashchange',openSettingsFromHash);
 // Hold L+R+Start for two seconds on any pad: the gear tab, which still asks the question. Every host.
 let shortcutHeld=0,shortcutFired=false;
 const shortcutTimer=win.setInterval?.(()=>{if(disposed)return;let pad=null;try{pad=[...(win.navigator?.getGamepads?.()||[])].find(p=>p?.connected);}catch{}
  if(pad?.buttons[4]?.pressed&&pad?.buttons[5]?.pressed&&pad?.buttons[9]?.pressed){const now=Date.now();if(!shortcutHeld)shortcutHeld=now;if(now-shortcutHeld>2000&&!shortcutFired){shortcutFired=true;win.location.hash='options';}}else{shortcutHeld=0;shortcutFired=false;}},100);
 // Resume the remembered player immediately; their chip remains available to switch.
 renderPlayer();
 win.fetch('/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({state:'picker',errors:[]})}).catch(()=>{});
 return {state,show,dispose,refreshCatalog};
}
return {createState,mount,challenge,startBattery,startWifi,startCatalogChecks,startGameUpdates,sweepGameUpdates,prepareStarter};
});
