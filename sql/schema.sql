-- =====================================================
-- Banco de dados da Clínica Médica (Supabase / PostgreSQL)
-- Rode no Supabase: SQL Editor > New query > cole e execute.
--
-- Colunas *_cifrado guardam dados JÁ CRIPTOGRAFADOS pela aplicação
-- (AES-256-GCM). O banco nunca recebe nome, contato ou mensagem abertos.
-- =====================================================

create table if not exists usuarios (
    id                 bigint generated always as identity primary key,
    nome_cifrado       text not null,
    email_cifrado      text not null,
    email_indice       text not null unique,          -- HMAC-SHA256 do e-mail (busca)
    senha_hash         text not null,                 -- scrypt
    papel              text not null check (papel in ('admin', 'profissional')),
    departamento       text,
    aprovado           boolean not null default false,
    ativo              boolean not null default true,
    tentativas_falhas  integer not null default 0,
    bloqueado_ate      timestamptz,
    criado_em          timestamptz not null default now()
);

create table if not exists casos (
    id                 bigint generated always as identity primary key,
    nome_cifrado       text not null,
    contato_cifrado    text not null,
    mensagem_cifrado   text not null,
    motivo_cifrado     text,
    resposta_cifrado   text,
    categoria          text check (categoria in ('emergencia', 'clinico_geral', 'pediatria', 'cardiologia', 'dermatologia')),
    prioridade         text check (prioridade in ('vermelho', 'laranja', 'amarelo', 'verde', 'azul')),
    departamento       text,
    elevada_por_regra  boolean not null default false,
    origem_triagem     text,
    status             text not null check (status in ('triado', 'aguardando_triagem_manual', 'em_atendimento', 'concluido')),
    encaminhamento     text not null,
    triado_por         bigint references usuarios(id),
    criado_em          timestamptz not null default now()
);

create index if not exists casos_status_idx on casos (status);
create index if not exists casos_departamento_idx on casos (departamento);

create table if not exists agendamentos (
    id                 bigint generated always as identity primary key,
    paciente_cifrado   text not null,
    idade              integer not null check (idade between 0 and 120),
    especialidade      text not null,
    horario            text not null,
    tem_convenio       boolean not null default false,
    valor_base         double precision not null,
    valor_final        double precision not null,
    criado_em          timestamptz not null default now()
);

create table if not exists configuracoes (
    chave  text primary key,
    valor  jsonb not null
);

-- =====================================================
-- Row Level Security: ninguém acessa pelo navegador.
-- Sem políticas = acesso negado para as chaves "anon" e "authenticated".
-- Só o servidor (Vercel), com a chave service_role, consegue ler e gravar.
-- =====================================================
alter table usuarios      enable row level security;
alter table casos         enable row level security;
alter table agendamentos  enable row level security;
alter table configuracoes enable row level security;

revoke all on usuarios, casos, agendamentos, configuracoes from anon, authenticated;

-- Permissão para o servidor (papel service_role, usado pela Secret key sb_secret_...).
-- Projetos novos do Supabase podem não dar essa permissão automaticamente:
-- sem estas linhas, o servidor recebe "permission denied for table usuarios".
grant usage on schema public to service_role;
grant select, insert, update, delete on usuarios, casos, agendamentos, configuracoes to service_role;
grant usage, select on all sequences in schema public to service_role;
