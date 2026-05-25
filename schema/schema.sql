--
-- PostgreSQL database dump
--

\restrict 3xVeTNbZCXFslXCwe03JLqIcRU6gMGP15QyXfCQMhkNmrNSaR5eP6YqmXNdIcgF

-- Dumped from database version 16.10 (Homebrew)
-- Dumped by pg_dump version 16.10 (Homebrew)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: images; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.images (
    id integer NOT NULL,
    page_id integer,
    url text NOT NULL,
    caption text
);


--
-- Name: images_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.images_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: images_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.images_id_seq OWNED BY public.images.id;


--
-- Name: links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.links (
    id integer NOT NULL,
    parent_page integer,
    href text NOT NULL,
    is_internal boolean NOT NULL,
    section_id integer
);


--
-- Name: pages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pages (
    id integer NOT NULL,
    url text NOT NULL,
    title text,
    content_text text,
    page_type text DEFAULT 'content'::text NOT NULL,
    is_placeholder boolean DEFAULT false,
    source_url text,
    topic_id bigint,
    CONSTRAINT pages_page_type_check CHECK ((page_type = ANY (ARRAY['content'::text, 'topics_overview'::text, 'az_index'::text, 'topic_landing'::text, 'other'::text])))
);


--
-- Name: sections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sections (
    id integer NOT NULL,
    page_id integer NOT NULL,
    slug text,
    title text,
    "position" integer,
    content text,
    text text
);


--
-- Name: link_stats; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.link_stats AS
 SELECT p_from.title AS from_page,
    s.title AS from_section,
    p_to.title AS to_page,
    count(*) AS link_count
   FROM (((public.links l
     JOIN public.pages p_from ON ((l.parent_page = p_from.id)))
     LEFT JOIN public.sections s ON ((l.section_id = s.id)))
     LEFT JOIN public.pages p_to ON ((l.href = p_to.url)))
  WHERE (l.is_internal = true)
  GROUP BY p_from.title, s.title, p_to.title;


--
-- Name: links_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.links_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: links_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.links_id_seq OWNED BY public.links.id;


--
-- Name: pages_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.pages_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: pages_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.pages_id_seq OWNED BY public.pages.id;


--
-- Name: section_with_topic; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.section_with_topic AS
 SELECT s.id,
    s.page_id,
    s.slug,
    s.title,
    s."position",
    s.content,
    s.text,
    p.title AS topic_title,
    p.url AS topic_url
   FROM (public.sections s
     JOIN public.pages p ON ((s.page_id = p.id)));


--
-- Name: sections_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.sections_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: sections_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.sections_id_seq OWNED BY public.sections.id;


--
-- Name: tables; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tables (
    id integer NOT NULL,
    page_id integer,
    caption text,
    html text
);


--
-- Name: tables_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tables_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tables_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tables_id_seq OWNED BY public.tables.id;


--
-- Name: topics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.topics (
    id integer NOT NULL,
    name text NOT NULL,
    slug text,
    url text,
    landing_page_id integer,
    source_url text
);


--
-- Name: topics_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.topics_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: topics_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.topics_id_seq OWNED BY public.topics.id;


--
-- Name: v_sections_with_page; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_sections_with_page AS
 SELECT s.id,
    s.page_id,
    p.title AS parent_title,
    p.url AS parent_url,
    s.title,
    s.slug,
    s."position",
    s.content,
    s.text
   FROM (public.sections s
     JOIN public.pages p ON ((s.page_id = p.id)));


--
-- Name: v_topic_pages; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_topic_pages AS
 SELECT p.id AS page_id,
    p.url,
    p.title,
    p.page_type,
    p.is_placeholder,
    t.id AS topic_id,
    t.name AS topic_name,
    t.url AS topic_url
   FROM (public.pages p
     LEFT JOIN public.topics t ON ((p.topic_id = t.id)));


--
-- Name: images id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.images ALTER COLUMN id SET DEFAULT nextval('public.images_id_seq'::regclass);


--
-- Name: links id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.links ALTER COLUMN id SET DEFAULT nextval('public.links_id_seq'::regclass);


--
-- Name: pages id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pages ALTER COLUMN id SET DEFAULT nextval('public.pages_id_seq'::regclass);


--
-- Name: sections id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections ALTER COLUMN id SET DEFAULT nextval('public.sections_id_seq'::regclass);


--
-- Name: tables id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tables ALTER COLUMN id SET DEFAULT nextval('public.tables_id_seq'::regclass);


--
-- Name: topics id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics ALTER COLUMN id SET DEFAULT nextval('public.topics_id_seq'::regclass);


--
-- Name: images images_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.images
    ADD CONSTRAINT images_pkey PRIMARY KEY (id);


--
-- Name: links links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.links
    ADD CONSTRAINT links_pkey PRIMARY KEY (id);


--
-- Name: pages pages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pages
    ADD CONSTRAINT pages_pkey PRIMARY KEY (id);


--
-- Name: pages pages_url_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pages
    ADD CONSTRAINT pages_url_key UNIQUE (url);


--
-- Name: sections sections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT sections_pkey PRIMARY KEY (id);


--
-- Name: tables tables_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tables
    ADD CONSTRAINT tables_pkey PRIMARY KEY (id);


--
-- Name: topics topics_landing_page_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics
    ADD CONSTRAINT topics_landing_page_id_key UNIQUE (landing_page_id);


--
-- Name: topics topics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics
    ADD CONSTRAINT topics_pkey PRIMARY KEY (id);


--
-- Name: topics topics_slug_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics
    ADD CONSTRAINT topics_slug_key UNIQUE (slug);


--
-- Name: topics topics_url_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics
    ADD CONSTRAINT topics_url_key UNIQUE (url);


--
-- Name: topics topics_url_unique; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics
    ADD CONSTRAINT topics_url_unique UNIQUE (url);


--
-- Name: idx_pages_page_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pages_page_type ON public.pages USING btree (page_type);


--
-- Name: idx_pages_topic_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pages_topic_id ON public.pages USING btree (topic_id);


--
-- Name: topics_url_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX topics_url_uniq ON public.topics USING btree (url);


--
-- Name: uq_pages_url; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_pages_url ON public.pages USING btree (url);


--
-- Name: uq_topics_url; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_topics_url ON public.topics USING btree (url);


--
-- Name: images images_page_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.images
    ADD CONSTRAINT images_page_id_fkey FOREIGN KEY (page_id) REFERENCES public.pages(id) ON DELETE CASCADE;


--
-- Name: links links_parent_page_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.links
    ADD CONSTRAINT links_parent_page_fkey FOREIGN KEY (parent_page) REFERENCES public.pages(id) ON DELETE CASCADE;


--
-- Name: links links_section_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.links
    ADD CONSTRAINT links_section_id_fkey FOREIGN KEY (section_id) REFERENCES public.sections(id);


--
-- Name: pages pages_topic_id_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pages
    ADD CONSTRAINT pages_topic_id_fk FOREIGN KEY (topic_id) REFERENCES public.topics(id) ON DELETE SET NULL;


--
-- Name: sections sections_page_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT sections_page_id_fkey FOREIGN KEY (page_id) REFERENCES public.pages(id) ON DELETE CASCADE;


--
-- Name: tables tables_page_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tables
    ADD CONSTRAINT tables_page_id_fkey FOREIGN KEY (page_id) REFERENCES public.pages(id) ON DELETE CASCADE;


--
-- Name: topics topics_landing_page_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.topics
    ADD CONSTRAINT topics_landing_page_id_fkey FOREIGN KEY (landing_page_id) REFERENCES public.pages(id) ON DELETE SET NULL;


--
-- PostgreSQL database dump complete
--

\unrestrict 3xVeTNbZCXFslXCwe03JLqIcRU6gMGP15QyXfCQMhkNmrNSaR5eP6YqmXNdIcgF

