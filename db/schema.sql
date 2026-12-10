-- =============================================================
-- Esquema del dashboard de redes de Aunt Jemima (Datalítica / Catorce Días)
-- PostgreSQL LOCAL en el OptiPlex. Base: "auntjemima". CLIENT_ID = 'auntjemima'.
-- Es la única fuente de datos; la página web se hornea al construir (no consulta en vivo).
-- Los datos entran al backup nocturno (restic). Modelado sobre Comapan; captura SIN Apify (OptiPlex).
-- Crear:  createdb auntjemima && psql -d auntjemima -f db/schema.sql
-- =============================================================

-- Cuentas (una fila por red). Hoy solo Instagram; FB/TikTok listas para después.
create table if not exists cuentas (
  client_id   text not null default 'auntjemima',
  red         text not null check (red in ('instagram', 'facebook', 'tiktok')),
  handle      text not null,
  url         text not null,
  activa      boolean not null default true,
  primary key (client_id, red)
);

-- Publicaciones capturadas (datos públicos, por nosotros, sin Apify).
create table if not exists publicaciones (
  client_id       text not null default 'auntjemima',
  red             text not null,
  codigo          text not null,                 -- shortcode/id de la publicación
  url             text,
  fecha           timestamptz not null,
  mes             text not null,                 -- 'YYYY-MM' en America/Bogota
  tipo            text,                          -- reel | imagen | carrusel | video
  likes           integer,
  comentarios     integer,
  reproducciones  integer,                       -- solo reels/videos; null = no aplica
  likes_ocultos   boolean not null default false,-- ocultos: marca, nunca 0
  es_colaboracion boolean not null default false,
  colaboradores   text[],                        -- handles de creadores (ej. @b.eats___)
  imagen_sha256   text,                          -- huella de la imagen guardada
  fuente          text not null default 'instagram-sin-sesion',
  capturada_en    timestamptz not null default now(),
  primary key (client_id, red, codigo)
);
create index if not exists publicaciones_mes on publicaciones (client_id, red, mes);

-- Seguidores exactos al cierre de cada mes (nunca redondeados; jun–nov = sin fila = 'n/d').
create table if not exists seguidores_mes (
  client_id   text not null default 'auntjemima',
  red         text not null,
  mes         text not null,                     -- 'YYYY-MM'
  seguidores  integer not null,
  medido_en   timestamptz not null default now(),
  fuente      text not null default 'optiplex',
  primary key (client_id, red, mes)
);

-- Imágenes de las publicaciones (archivo + huella + origen), para que el PDF/HTML no dependa de IG.
create table if not exists imagenes (
  id            bigserial primary key,
  client_id     text not null default 'auntjemima',
  red           text not null,
  codigo        text not null,
  formato       text not null,                   -- image/jpeg, image/png
  bytes         integer not null,
  sha256        text not null,
  ruta          text,                            -- dónde está en el OptiPlex
  capturada_en  timestamptz not null default now(),
  unique (client_id, red, codigo, sha256)
);
