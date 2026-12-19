# Acadence deployed schema at V8

PostgreSQL 18.6 with pgvector 0.8.7 in `acadence_db.public`. This catalog snapshot includes constraint-backed indexes.

## course_memberships

| Column | Type | Nullable | Default |
|---|---|---|---|
| `membership_id` | bigint | No | identity by default |
| `user_id` | bigint | No |  |
| `offering_id` | bigint | No |  |
| `role` | character varying(20) | No |  |
| `joined_at` | timestamp with time zone | No |  |

### Keys and checks

- `chk_course_memberships_role`  `CHECK (((role)::text = ANY ((ARRAY['STUDENT'::character varying, 'PROFESSOR'::character varying, 'TA'::character varying])::text[])))`
- `course_memberships_pkey`  `PRIMARY KEY (membership_id)`
- `fk_course_memberships_offering`  `FOREIGN KEY (offering_id) REFERENCES course_offerings(offering_id) ON DELETE RESTRICT`
- `fk_course_memberships_user`  `FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE RESTRICT`
- `uk_course_memberships_user_offering`  `UNIQUE (user_id, offering_id)`

### Indexes

```sql
CREATE UNIQUE INDEX course_memberships_pkey ON public.course_memberships USING btree (membership_id);
CREATE INDEX idx_course_memberships_offering ON public.course_memberships USING btree (offering_id);
CREATE UNIQUE INDEX uk_course_memberships_user_offering ON public.course_memberships USING btree (user_id, offering_id);
```

## course_offerings

| Column | Type | Nullable | Default |
|---|---|---|---|
| `offering_id` | bigint | No | identity by default |
| `course_id` | bigint | No |  |
| `semester` | character varying(20) | No |  |
| `year` | integer | No |  |
| `section` | character varying(20) | No |  |
| `status` | character varying(20) | No | 'ACTIVE'::character varying |

### Keys and checks

- `chk_course_offerings_semester`  `CHECK (((semester)::text = ANY ((ARRAY['SPRING'::character varying, 'SUMMER'::character varying, 'FALL'::character varying])::text[])))`
- `chk_course_offerings_year`  `CHECK ((year > 0))`
- `course_offerings_course_id_fkey`  `FOREIGN KEY (course_id) REFERENCES courses(course_id)`
- `course_offerings_pkey`  `PRIMARY KEY (offering_id)`
- `course_offerings_status_check`  `CHECK (((status)::text = ANY ((ARRAY['ACTIVE'::character varying, 'ARCHIVED'::character varying])::text[])))`
- `uk_course_offerings_course_term_section`  `UNIQUE (course_id, semester, year, section)`

### Indexes

```sql
CREATE UNIQUE INDEX course_offerings_pkey ON public.course_offerings USING btree (offering_id);
CREATE UNIQUE INDEX uk_course_offerings_course_term_section ON public.course_offerings USING btree (course_id, semester, year, section);
```

## courses

| Column | Type | Nullable | Default |
|---|---|---|---|
| `course_id` | bigint | No | identity by default |
| `course_code` | character varying(30) | No |  |
| `course_name` | character varying(255) | No |  |
| `description` | text | Yes |  |
| `created_at` | timestamp with time zone | No |  |
| `updated_at` | timestamp with time zone | No |  |

### Keys and checks

- `courses_course_code_key`  `UNIQUE (course_code)`
- `courses_pkey`  `PRIMARY KEY (course_id)`

### Indexes

```sql
CREATE UNIQUE INDEX courses_course_code_key ON public.courses USING btree (course_code);
CREATE UNIQUE INDEX courses_pkey ON public.courses USING btree (course_id);
```

## document_chunks

| Column | Type | Nullable | Default |
|---|---|---|---|
| `chunk_id` | text | No |  |
| `resource_id` | bigint | No |  |
| `offering_id` | bigint | No |  |
| `chunk_index` | integer | No |  |
| `parent_chunk_id` | text | Yes |  |
| `subchunk_index` | integer | No |  |
| `content_type` | text | No |  |
| `text` | text | No |  |
| `headings` | text[] | No |  |
| `page_numbers` | integer[] | No |  |
| `source_refs` | text[] | No |  |
| `processing_status` | text | No |  |
| `embedding` | vector(384) | Yes |  |

### Keys and checks

- `chk_document_chunks_embedding_status`  `CHECK (((processing_status <> 'ready_for_embedding'::text) AND ((embedding IS NOT NULL) = (processing_status = 'embedded'::text))))`
- `document_chunks_chunk_index_check`  `CHECK ((chunk_index >= 0))`
- `document_chunks_pkey`  `PRIMARY KEY (chunk_id)`
- `document_chunks_subchunk_index_check`  `CHECK ((subchunk_index >= 0))`
- `fk_document_chunks_resource_offering`  `FOREIGN KEY (resource_id, offering_id) REFERENCES resources(resource_id, offering_id)`
- `uk_document_chunks_resource_position`  `UNIQUE (resource_id, chunk_index)`

### Indexes

```sql
CREATE UNIQUE INDEX document_chunks_pkey ON public.document_chunks USING btree (chunk_id);
CREATE INDEX idx_document_chunks_offering ON public.document_chunks USING btree (offering_id);
CREATE INDEX idx_document_chunks_resource_parent ON public.document_chunks USING btree (resource_id, parent_chunk_id, subchunk_index) WHERE (parent_chunk_id IS NOT NULL);
CREATE UNIQUE INDEX uk_document_chunks_resource_position ON public.document_chunks USING btree (resource_id, chunk_index);
```

## flyway_schema_history

| Column | Type | Nullable | Default |
|---|---|---|---|
| `installed_rank` | integer | No |  |
| `version` | character varying(50) | Yes |  |
| `description` | character varying(200) | No |  |
| `type` | character varying(20) | No |  |
| `script` | character varying(1000) | No |  |
| `checksum` | integer | Yes |  |
| `installed_by` | character varying(100) | No |  |
| `installed_on` | timestamp without time zone | No | now() |
| `execution_time` | integer | No |  |
| `success` | boolean | No |  |

### Keys and checks

- `flyway_schema_history_pk`  `PRIMARY KEY (installed_rank)`

### Indexes

```sql
CREATE UNIQUE INDEX flyway_schema_history_pk ON public.flyway_schema_history USING btree (installed_rank);
CREATE INDEX flyway_schema_history_s_idx ON public.flyway_schema_history USING btree (success);
```

## resource_access

| Column | Type | Nullable | Default |
|---|---|---|---|
| `resource_id` | bigint | No |  |
| `offering_id` | bigint | No |  |
| `user_id` | bigint | No |  |
| `permission` | character varying(10) | No | 'READ'::character varying |

### Keys and checks

- `resource_access_permission_check`  `CHECK (((permission)::text = 'READ'::text))`
- `resource_access_pkey`  `PRIMARY KEY (resource_id, user_id)`
- `resource_access_resource_id_offering_id_fkey`  `FOREIGN KEY (resource_id, offering_id) REFERENCES resources(resource_id, offering_id) ON DELETE CASCADE`
- `resource_access_user_id_offering_id_fkey`  `FOREIGN KEY (user_id, offering_id) REFERENCES course_memberships(user_id, offering_id) ON DELETE CASCADE`

### Indexes

```sql
CREATE INDEX idx_resource_access_member ON public.resource_access USING btree (user_id, offering_id);
CREATE UNIQUE INDEX resource_access_pkey ON public.resource_access USING btree (resource_id, user_id);
```

## resources

| Column | Type | Nullable | Default |
|---|---|---|---|
| `resource_id` | bigint | No | identity by default |
| `offering_id` | bigint | No |  |
| `uploaded_by_id` | bigint | Yes |  |
| `title` | text | Yes |  |
| `resource_type` | character varying(50) | Yes |  |
| `visibility` | character varying(20) | No | 'RESTRICTED'::character varying |
| `original_filename` | text | Yes |  |
| `mime_type` | text | Yes |  |
| `storage_key` | text | Yes |  |
| `sha256` | character varying(64) | Yes |  |
| `processing_status` | character varying(20) | No | 'PENDING'::character varying |
| `created_at` | timestamp with time zone | Yes | now() |
| `updated_at` | timestamp with time zone | Yes | now() |
| `ingestion_version` | bigint | No | 0 |
| `lease_until` | timestamp with time zone | Yes |  |

### Keys and checks

- `chk_registered_resource`  `CHECK ((((uploaded_by_id IS NULL) AND (sha256 IS NULL)) OR ((uploaded_by_id IS NOT NULL) AND (sha256 IS NOT NULL) AND (title IS NOT NULL) AND (resource_type IS NOT NULL) AND (original_filename IS NOT NULL) AND (mime_type IS NOT NULL) AND (storage_key IS NOT NULL))))`
- `chk_resource_lease`  `CHECK ((((processing_status)::text = 'PROCESSING'::text) = (lease_until IS NOT NULL)))`
- `resources_ingestion_version_check`  `CHECK ((ingestion_version >= 0))`
- `resources_offering_id_fkey`  `FOREIGN KEY (offering_id) REFERENCES course_offerings(offering_id)`
- `resources_pkey`  `PRIMARY KEY (resource_id)`
- `resources_processing_status_check`  `CHECK (((processing_status)::text = ANY ((ARRAY['PENDING'::character varying, 'PROCESSING'::character varying, 'READY'::character varying, 'FAILED'::character varying])::text[])))`
- `resources_sha256_check`  `CHECK (((sha256)::text ~ '^[0-9a-f]{64}$'::text))`
- `resources_uploaded_by_id_fkey`  `FOREIGN KEY (uploaded_by_id) REFERENCES users(user_id)`
- `resources_visibility_check`  `CHECK (((visibility)::text = ANY ((ARRAY['COURSE'::character varying, 'STAFF_ONLY'::character varying, 'RESTRICTED'::character varying])::text[])))`
- `uk_resources_resource_offering`  `UNIQUE (resource_id, offering_id)`
- `uk_resources_upload`  `UNIQUE (offering_id, uploaded_by_id, sha256)`

### Indexes

```sql
CREATE INDEX idx_resources_offering_id ON public.resources USING btree (offering_id);
CREATE UNIQUE INDEX resources_pkey ON public.resources USING btree (resource_id);
CREATE UNIQUE INDEX uk_resources_resource_offering ON public.resources USING btree (resource_id, offering_id);
CREATE UNIQUE INDEX uk_resources_upload ON public.resources USING btree (offering_id, uploaded_by_id, sha256);
```

## user_platform_roles

| Column | Type | Nullable | Default |
|---|---|---|---|
| `user_platform_role_id` | bigint | No | identity by default |
| `user_id` | bigint | No |  |
| `role` | character varying(30) | No |  |

### Keys and checks

- `chk_user_platform_roles_role`  `CHECK (((role)::text = 'ACADENCE_ADMIN'::text))`
- `fk_user_platform_roles_user`  `FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE RESTRICT`
- `uk_user_platform_roles_user_role`  `UNIQUE (user_id, role)`
- `user_platform_roles_pkey`  `PRIMARY KEY (user_platform_role_id)`

### Indexes

```sql
CREATE UNIQUE INDEX uk_user_platform_roles_user_role ON public.user_platform_roles USING btree (user_id, role);
CREATE UNIQUE INDEX user_platform_roles_pkey ON public.user_platform_roles USING btree (user_platform_role_id);
```

## users

| Column | Type | Nullable | Default |
|---|---|---|---|
| `user_id` | bigint | No | identity by default |
| `full_name` | character varying(100) | No |  |
| `email` | character varying(255) | No |  |
| `password_hash` | character varying(255) | No |  |
| `account_status` | character varying(20) | No |  |
| `created_at` | timestamp(6) with time zone | No |  |
| `updated_at` | timestamp(6) with time zone | No |  |

### Keys and checks

- `chk_users_account_status`  `CHECK (((account_status)::text = ANY ((ARRAY['ACTIVE'::character varying, 'DISABLED'::character varying])::text[])))`
- `users_email_key`  `UNIQUE (email)`
- `users_pkey`  `PRIMARY KEY (user_id)`

### Indexes

```sql
CREATE UNIQUE INDEX users_email_key ON public.users USING btree (email);
CREATE UNIQUE INDEX users_pkey ON public.users USING btree (user_id);
```
