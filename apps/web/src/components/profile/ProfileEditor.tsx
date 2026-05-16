/**
 * ProfileEditor — tabbed editor for the full LinkedIn-shaped profile (PRD §9.1).
 *
 * Each tab owns its own react-hook-form schema. The top-level "Save" button
 * dispatches PATCH /profiles/:id with the merged payload (Basics fields plus
 * any list-section adds/removes the user performed in this session).
 *
 * For list-shaped sections (Experience, Education, Skills, ...) we render a
 * lightweight inline editor: each row is its own form row, with an "Add row"
 * button at the bottom. List sub-section persistence is owned by the parent
 * page (this component is purely presentational over `value`/`onChange`).
 */
import * as React from 'react';
import { useForm } from 'react-hook-form';
import { Loader2, Plus, Trash2 } from 'lucide-react';
import { z } from 'zod';

import {
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  Input,
  Label,
  Switch,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
} from '@/components/ui';
import { cn } from '@/lib/cn';
import type {
  Award,
  Certificate,
  Education,
  Experience,
  Language,
  Profile,
  Project,
  Publication,
  Recommendation,
  Skill,
  SocialLink,
  Volunteer,
} from '@/lib/types';

import ProfileImportDialog from './ProfileImportDialog';

const TABS = [
  'basics',
  'experience',
  'education',
  'skills',
  'languages',
  'projects',
  'certificates',
  'publications',
  'awards',
  'volunteer',
  'recommendations',
  'social',
  'attachments',
] as const;
export type ProfileTab = (typeof TABS)[number];

const TAB_LABEL: Record<ProfileTab, string> = {
  basics: 'Basics',
  experience: 'Experience',
  education: 'Education',
  skills: 'Skills',
  languages: 'Languages',
  projects: 'Projects',
  certificates: 'Certificates',
  publications: 'Publications',
  awards: 'Awards',
  volunteer: 'Volunteer',
  recommendations: 'Recommendations',
  social: 'Social',
  attachments: 'Attachments',
};

// ────────────────────────────────────────────────────────────────────────────
// Basics form schema
// ────────────────────────────────────────────────────────────────────────────

const basicsSchema = z.object({
  first_name: z.string().max(120).optional().or(z.literal('')),
  last_name: z.string().max(120).optional().or(z.literal('')),
  headline: z.string().max(220).optional().or(z.literal('')),
  pronouns: z.string().max(60).optional().or(z.literal('')),
  current_position: z.string().max(220).optional().or(z.literal('')),
  location: z.string().max(120).optional().or(z.literal('')),
  country: z.string().max(60).optional().or(z.literal('')),
  email: z.string().email().optional().or(z.literal('')),
  phone: z.string().max(60).optional().or(z.literal('')),
  summary: z.string().max(4000).optional().or(z.literal('')),
  linkedin_url: z.string().url().optional().or(z.literal('')),
  github_url: z.string().url().optional().or(z.literal('')),
  website_url: z.string().url().optional().or(z.literal('')),
  open_to_work: z.boolean().optional(),
});

export type BasicsFormValues = z.infer<typeof basicsSchema>;

// ────────────────────────────────────────────────────────────────────────────
// Component props
// ────────────────────────────────────────────────────────────────────────────

export interface ProfileEditorSections {
  experiences?: Experience[];
  educations?: Education[];
  skills?: Skill[];
  languages?: Language[];
  projects?: Project[];
  certificates?: Certificate[];
  publications?: Publication[];
  awards?: Award[];
  volunteer?: Volunteer[];
  recommendations?: Recommendation[];
  social?: SocialLink[];
}

export interface ProfileEditorProps {
  profile: Profile;
  sections?: ProfileEditorSections;
  saving?: boolean;
  onSave: (patch: Partial<Profile>) => void | Promise<void>;
  /** Optional callback when the user adds / edits / removes a list row. */
  onSectionsChange?: (sections: ProfileEditorSections) => void;
  /** Optional callback after a successful import — page reloads sections. */
  onImported?: (importJobId: string) => void;
  className?: string;
}

export default function ProfileEditor({
  profile,
  sections,
  saving,
  onSave,
  onSectionsChange,
  onImported,
  className,
}: ProfileEditorProps) {
  const [tab, setTab] = React.useState<ProfileTab>('basics');
  const [importOpen, setImportOpen] = React.useState(false);
  const [importMode, setImportMode] = React.useState<'file' | 'linkedin' | 'credly'>(
    'file',
  );
  const [localSections, setLocalSections] = React.useState<ProfileEditorSections>(
    sections ?? {},
  );

  React.useEffect(() => {
    setLocalSections(sections ?? {});
  }, [sections]);

  const updateSections = React.useCallback(
    (patch: ProfileEditorSections) => {
      setLocalSections((prev) => {
        const next = { ...prev, ...patch };
        onSectionsChange?.(next);
        return next;
      });
    },
    [onSectionsChange],
  );

  // Basics form
  const {
    register,
    handleSubmit,
    formState: { errors, isDirty },
    reset,
    watch,
    setValue,
  } = useForm<BasicsFormValues>({
    defaultValues: {
      first_name: profile.first_name ?? '',
      last_name: profile.last_name ?? '',
      headline: profile.headline ?? '',
      pronouns: profile.pronouns ?? '',
      current_position: profile.current_position ?? '',
      location: profile.location ?? '',
      country: profile.country ?? '',
      email: profile.email ?? '',
      phone: profile.phone ?? '',
      summary: profile.summary ?? '',
      linkedin_url: profile.linkedin_url ?? '',
      github_url: profile.github_url ?? '',
      website_url: profile.website_url ?? '',
      open_to_work: profile.open_to_work,
    },
  });

  React.useEffect(() => {
    reset({
      first_name: profile.first_name ?? '',
      last_name: profile.last_name ?? '',
      headline: profile.headline ?? '',
      pronouns: profile.pronouns ?? '',
      current_position: profile.current_position ?? '',
      location: profile.location ?? '',
      country: profile.country ?? '',
      email: profile.email ?? '',
      phone: profile.phone ?? '',
      summary: profile.summary ?? '',
      linkedin_url: profile.linkedin_url ?? '',
      github_url: profile.github_url ?? '',
      website_url: profile.website_url ?? '',
      open_to_work: profile.open_to_work,
    });
  }, [profile, reset]);

  const onSubmit = handleSubmit(async (values) => {
    const parsed = basicsSchema.parse(values);
    // Include child collections so PATCH /profiles/{id} replaces them
    // server-side (matches packages.domain.models.UpdateProfileRequest).
    // `localSections.social` maps to the backend's `social_links` column.
    const sectionsPatch: Partial<Profile> = {};
    if (localSections.experiences !== undefined)
      sectionsPatch.experiences = localSections.experiences;
    if (localSections.educations !== undefined)
      sectionsPatch.educations = localSections.educations;
    if (localSections.skills !== undefined)
      sectionsPatch.skills = localSections.skills;
    if (localSections.languages !== undefined)
      sectionsPatch.languages = localSections.languages;
    if (localSections.projects !== undefined)
      sectionsPatch.projects = localSections.projects;
    if (localSections.certificates !== undefined)
      sectionsPatch.certificates = localSections.certificates;
    if (localSections.publications !== undefined)
      sectionsPatch.publications = localSections.publications;
    if (localSections.awards !== undefined)
      sectionsPatch.awards = localSections.awards;
    if (localSections.volunteer !== undefined)
      sectionsPatch.volunteer = localSections.volunteer;
    if (localSections.recommendations !== undefined)
      sectionsPatch.recommendations = localSections.recommendations;
    if (localSections.social !== undefined)
      sectionsPatch.social_links = localSections.social;

    const patch: Partial<Profile> = {
      first_name: parsed.first_name || null,
      last_name: parsed.last_name || null,
      headline: parsed.headline || null,
      pronouns: parsed.pronouns || null,
      current_position: parsed.current_position || null,
      location: parsed.location || null,
      country: parsed.country || null,
      email: parsed.email || null,
      phone: parsed.phone || null,
      summary: parsed.summary || null,
      linkedin_url: parsed.linkedin_url || null,
      github_url: parsed.github_url || null,
      website_url: parsed.website_url || null,
      open_to_work: Boolean(parsed.open_to_work),
      ...sectionsPatch,
    };
    await onSave(patch);
  });

  const openImport = (mode: 'file' | 'linkedin' | 'credly') => {
    setImportMode(mode);
    setImportOpen(true);
  };

  return (
    <div className={cn('space-y-4', className)}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold tracking-tight">{profile.label}</h2>
        <div className="flex items-center gap-2">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary" size="sm">
                Import…
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => openImport('file')}>
                From PDF / DOCX / Image
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => openImport('linkedin')}>
                From LinkedIn URL
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => openImport('credly')}>
                From Credly
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Button
            type="button"
            onClick={onSubmit}
            loading={saving}
            disabled={!isDirty && !saving}
          >
            Save
          </Button>
        </div>
      </div>

      <Tabs value={tab} onValueChange={(v) => setTab(v as ProfileTab)}>
        <TabsList className="flex flex-wrap h-auto">
          {TABS.map((t) => (
            <TabsTrigger key={t} value={t}>
              {TAB_LABEL[t]}
            </TabsTrigger>
          ))}
        </TabsList>

        {/* ── Basics ─────────────────────────────────────────────────── */}
        <TabsContent value="basics">
          <Card>
            <CardHeader>
              <CardTitle>Basics</CardTitle>
            </CardHeader>
            <CardContent>
              <form
                className="grid grid-cols-1 md:grid-cols-2 gap-4"
                onSubmit={onSubmit}
                noValidate
              >
                <Field label="First name" error={errors.first_name?.message}>
                  <Input {...register('first_name')} />
                </Field>
                <Field label="Last name" error={errors.last_name?.message}>
                  <Input {...register('last_name')} />
                </Field>
                <Field
                  label="Headline"
                  error={errors.headline?.message}
                  className="md:col-span-2"
                >
                  <Input {...register('headline')} />
                </Field>
                <Field label="Pronouns" error={errors.pronouns?.message}>
                  <Input {...register('pronouns')} placeholder="they/them" />
                </Field>
                <Field
                  label="Current position"
                  error={errors.current_position?.message}
                >
                  <Input {...register('current_position')} />
                </Field>
                <Field label="Location" error={errors.location?.message}>
                  <Input {...register('location')} />
                </Field>
                <Field label="Country" error={errors.country?.message}>
                  <Input {...register('country')} />
                </Field>
                <Field label="Email" error={errors.email?.message}>
                  <Input type="email" {...register('email')} />
                </Field>
                <Field label="Phone" error={errors.phone?.message}>
                  <Input {...register('phone')} />
                </Field>
                <Field
                  label="Summary"
                  error={errors.summary?.message}
                  className="md:col-span-2"
                >
                  <Textarea rows={5} {...register('summary')} />
                </Field>
                <Field label="LinkedIn URL" error={errors.linkedin_url?.message}>
                  <Input {...register('linkedin_url')} placeholder="https://linkedin.com/in/…" />
                </Field>
                <Field label="GitHub URL" error={errors.github_url?.message}>
                  <Input {...register('github_url')} placeholder="https://github.com/…" />
                </Field>
                <Field
                  label="Website URL"
                  error={errors.website_url?.message}
                  className="md:col-span-2"
                >
                  <Input {...register('website_url')} placeholder="https://…" />
                </Field>
                <div className="md:col-span-2 flex items-center gap-3 pt-2">
                  <Switch
                    checked={Boolean(watch('open_to_work'))}
                    onCheckedChange={(v) => setValue('open_to_work', Boolean(v), { shouldDirty: true })}
                    id="open_to_work"
                  />
                  <Label htmlFor="open_to_work">Open to work</Label>
                </div>
              </form>
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── Experience ─────────────────────────────────────────────── */}
        <TabsContent value="experience">
          <ListSection
            title="Experience"
            items={localSections.experiences ?? []}
            empty="No experience yet."
            onChange={(items) => updateSections({ experiences: items as Experience[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                company: '',
                title: '',
                is_current: false,
                display_order: (localSections.experiences?.length ?? 0) + 1,
              }) as Experience
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Company">
                  <Input
                    value={row.company}
                    onChange={(e) => setRow({ ...row, company: e.target.value })}
                  />
                </Field>
                <Field label="Title">
                  <Input
                    value={row.title}
                    onChange={(e) => setRow({ ...row, title: e.target.value })}
                  />
                </Field>
                <Field label="Location">
                  <Input
                    value={row.location ?? ''}
                    onChange={(e) => setRow({ ...row, location: e.target.value })}
                  />
                </Field>
                <Field label="Employment type">
                  <Input
                    value={row.employment_type ?? ''}
                    onChange={(e) => setRow({ ...row, employment_type: e.target.value })}
                  />
                </Field>
                <Field label="Start date">
                  <Input
                    type="date"
                    value={row.start_date ?? ''}
                    onChange={(e) => setRow({ ...row, start_date: e.target.value })}
                  />
                </Field>
                <Field label="End date">
                  <Input
                    type="date"
                    value={row.end_date ?? ''}
                    onChange={(e) => setRow({ ...row, end_date: e.target.value })}
                    disabled={row.is_current}
                  />
                </Field>
                <div className="flex items-center gap-2">
                  <Switch
                    checked={row.is_current}
                    onCheckedChange={(v) =>
                      setRow({ ...row, is_current: Boolean(v) })
                    }
                  />
                  <Label>Current role</Label>
                </div>
                <Field label="Description" className="md:col-span-2">
                  <Textarea
                    rows={3}
                    value={row.description ?? ''}
                    onChange={(e) => setRow({ ...row, description: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Education ──────────────────────────────────────────────── */}
        <TabsContent value="education">
          <ListSection
            title="Education"
            items={localSections.educations ?? []}
            empty="No education yet."
            onChange={(items) => updateSections({ educations: items as Education[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                school: '',
                display_order: (localSections.educations?.length ?? 0) + 1,
              }) as Education
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="School">
                  <Input
                    value={row.school}
                    onChange={(e) => setRow({ ...row, school: e.target.value })}
                  />
                </Field>
                <Field label="Degree">
                  <Input
                    value={row.degree ?? ''}
                    onChange={(e) => setRow({ ...row, degree: e.target.value })}
                  />
                </Field>
                <Field label="Field of study">
                  <Input
                    value={row.field_of_study ?? ''}
                    onChange={(e) => setRow({ ...row, field_of_study: e.target.value })}
                  />
                </Field>
                <Field label="Grade">
                  <Input
                    value={row.grade ?? ''}
                    onChange={(e) => setRow({ ...row, grade: e.target.value })}
                  />
                </Field>
                <Field label="Start date">
                  <Input
                    type="date"
                    value={row.start_date ?? ''}
                    onChange={(e) => setRow({ ...row, start_date: e.target.value })}
                  />
                </Field>
                <Field label="End date">
                  <Input
                    type="date"
                    value={row.end_date ?? ''}
                    onChange={(e) => setRow({ ...row, end_date: e.target.value })}
                  />
                </Field>
                <Field label="Activities" className="md:col-span-2">
                  <Input
                    value={row.activities ?? ''}
                    onChange={(e) => setRow({ ...row, activities: e.target.value })}
                  />
                </Field>
                <Field label="Description" className="md:col-span-2">
                  <Textarea
                    rows={3}
                    value={row.description ?? ''}
                    onChange={(e) => setRow({ ...row, description: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Skills ─────────────────────────────────────────────────── */}
        <TabsContent value="skills">
          <ListSection
            title="Skills"
            items={localSections.skills ?? []}
            empty="No skills yet."
            onChange={(items) => updateSections({ skills: items as Skill[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                name: '',
                endorsements: 0,
                is_top_skill: false,
                display_order: (localSections.skills?.length ?? 0) + 1,
              }) as Skill
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <Field label="Name">
                  <Input
                    value={row.name}
                    onChange={(e) => setRow({ ...row, name: e.target.value })}
                  />
                </Field>
                <Field label="Level">
                  <Input
                    value={row.level ?? ''}
                    onChange={(e) =>
                      setRow({
                        ...row,
                        level: (e.target.value || null) as Skill['level'],
                      })
                    }
                    placeholder="beginner / intermediate / advanced / expert"
                  />
                </Field>
                <Field label="Years experience">
                  <Input
                    type="number"
                    value={row.years_experience ?? 0}
                    onChange={(e) =>
                      setRow({ ...row, years_experience: Number(e.target.value) })
                    }
                  />
                </Field>
                <div className="flex items-center gap-2">
                  <Switch
                    checked={row.is_top_skill}
                    onCheckedChange={(v) => setRow({ ...row, is_top_skill: Boolean(v) })}
                  />
                  <Label>Top skill</Label>
                </div>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Languages ──────────────────────────────────────────────── */}
        <TabsContent value="languages">
          <ListSection
            title="Languages"
            items={localSections.languages ?? []}
            empty="No languages yet."
            onChange={(items) => updateSections({ languages: items as Language[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                name: '',
              }) as Language
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Language">
                  <Input
                    value={row.name}
                    onChange={(e) => setRow({ ...row, name: e.target.value })}
                  />
                </Field>
                <Field label="Proficiency">
                  <Input
                    value={row.proficiency ?? ''}
                    onChange={(e) =>
                      setRow({
                        ...row,
                        proficiency: (e.target.value || null) as Language['proficiency'],
                      })
                    }
                    placeholder="elementary / professional / native …"
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Projects ───────────────────────────────────────────────── */}
        <TabsContent value="projects">
          <ListSection
            title="Projects"
            items={localSections.projects ?? []}
            empty="No projects yet."
            onChange={(items) => updateSections({ projects: items as Project[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                name: '',
              }) as Project
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Name">
                  <Input
                    value={row.name}
                    onChange={(e) => setRow({ ...row, name: e.target.value })}
                  />
                </Field>
                <Field label="URL">
                  <Input
                    value={row.url ?? ''}
                    onChange={(e) => setRow({ ...row, url: e.target.value })}
                  />
                </Field>
                <Field label="Start date">
                  <Input
                    type="date"
                    value={row.start_date ?? ''}
                    onChange={(e) => setRow({ ...row, start_date: e.target.value })}
                  />
                </Field>
                <Field label="End date">
                  <Input
                    type="date"
                    value={row.end_date ?? ''}
                    onChange={(e) => setRow({ ...row, end_date: e.target.value })}
                  />
                </Field>
                <Field label="Description" className="md:col-span-2">
                  <Textarea
                    rows={3}
                    value={row.description ?? ''}
                    onChange={(e) => setRow({ ...row, description: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Certificates ───────────────────────────────────────────── */}
        <TabsContent value="certificates">
          <ListSection
            title="Certificates"
            items={localSections.certificates ?? []}
            empty="No certificates yet."
            onChange={(items) =>
              updateSections({ certificates: items as Certificate[] })
            }
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                name: '',
                issuing_organization: '',
                verification_status: 'unverified',
              }) as Certificate
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Name">
                  <Input
                    value={row.name}
                    onChange={(e) => setRow({ ...row, name: e.target.value })}
                  />
                </Field>
                <Field label="Issuing organization">
                  <Input
                    value={row.issuing_organization}
                    onChange={(e) =>
                      setRow({ ...row, issuing_organization: e.target.value })
                    }
                  />
                </Field>
                <Field label="Issue date">
                  <Input
                    type="date"
                    value={row.issue_date ?? ''}
                    onChange={(e) => setRow({ ...row, issue_date: e.target.value })}
                  />
                </Field>
                <Field label="Expiration date">
                  <Input
                    type="date"
                    value={row.expiration_date ?? ''}
                    onChange={(e) => setRow({ ...row, expiration_date: e.target.value })}
                  />
                </Field>
                <Field label="Credential ID">
                  <Input
                    value={row.credential_id ?? ''}
                    onChange={(e) => setRow({ ...row, credential_id: e.target.value })}
                  />
                </Field>
                <Field label="Credential URL">
                  <Input
                    value={row.credential_url ?? ''}
                    onChange={(e) => setRow({ ...row, credential_url: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Publications ───────────────────────────────────────────── */}
        <TabsContent value="publications">
          <ListSection
            title="Publications"
            items={localSections.publications ?? []}
            empty="No publications yet."
            onChange={(items) =>
              updateSections({ publications: items as Publication[] })
            }
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                title: '',
              }) as Publication
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Title">
                  <Input
                    value={row.title}
                    onChange={(e) => setRow({ ...row, title: e.target.value })}
                  />
                </Field>
                <Field label="Publisher">
                  <Input
                    value={row.publisher ?? ''}
                    onChange={(e) => setRow({ ...row, publisher: e.target.value })}
                  />
                </Field>
                <Field label="Publication date">
                  <Input
                    type="date"
                    value={row.publication_date ?? ''}
                    onChange={(e) => setRow({ ...row, publication_date: e.target.value })}
                  />
                </Field>
                <Field label="URL">
                  <Input
                    value={row.url ?? ''}
                    onChange={(e) => setRow({ ...row, url: e.target.value })}
                  />
                </Field>
                <Field label="Description" className="md:col-span-2">
                  <Textarea
                    rows={3}
                    value={row.description ?? ''}
                    onChange={(e) => setRow({ ...row, description: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Awards ─────────────────────────────────────────────────── */}
        <TabsContent value="awards">
          <ListSection
            title="Awards"
            items={localSections.awards ?? []}
            empty="No awards yet."
            onChange={(items) => updateSections({ awards: items as Award[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                title: '',
              }) as Award
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Title">
                  <Input
                    value={row.title}
                    onChange={(e) => setRow({ ...row, title: e.target.value })}
                  />
                </Field>
                <Field label="Issuer">
                  <Input
                    value={row.issuer ?? ''}
                    onChange={(e) => setRow({ ...row, issuer: e.target.value })}
                  />
                </Field>
                <Field label="Issue date">
                  <Input
                    type="date"
                    value={row.issue_date ?? ''}
                    onChange={(e) => setRow({ ...row, issue_date: e.target.value })}
                  />
                </Field>
                <Field label="Description" className="md:col-span-2">
                  <Textarea
                    rows={3}
                    value={row.description ?? ''}
                    onChange={(e) => setRow({ ...row, description: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Volunteer ──────────────────────────────────────────────── */}
        <TabsContent value="volunteer">
          <ListSection
            title="Volunteer"
            items={localSections.volunteer ?? []}
            empty="No volunteer entries yet."
            onChange={(items) => updateSections({ volunteer: items as Volunteer[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                organization: '',
              }) as Volunteer
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Organization">
                  <Input
                    value={row.organization}
                    onChange={(e) => setRow({ ...row, organization: e.target.value })}
                  />
                </Field>
                <Field label="Role">
                  <Input
                    value={row.role ?? ''}
                    onChange={(e) => setRow({ ...row, role: e.target.value })}
                  />
                </Field>
                <Field label="Cause">
                  <Input
                    value={row.cause ?? ''}
                    onChange={(e) => setRow({ ...row, cause: e.target.value })}
                  />
                </Field>
                <Field label="Start date">
                  <Input
                    type="date"
                    value={row.start_date ?? ''}
                    onChange={(e) => setRow({ ...row, start_date: e.target.value })}
                  />
                </Field>
                <Field label="End date">
                  <Input
                    type="date"
                    value={row.end_date ?? ''}
                    onChange={(e) => setRow({ ...row, end_date: e.target.value })}
                  />
                </Field>
                <Field label="Description" className="md:col-span-2">
                  <Textarea
                    rows={3}
                    value={row.description ?? ''}
                    onChange={(e) => setRow({ ...row, description: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Recommendations ────────────────────────────────────────── */}
        <TabsContent value="recommendations">
          <ListSection
            title="Recommendations"
            items={localSections.recommendations ?? []}
            empty="No recommendations yet."
            onChange={(items) =>
              updateSections({ recommendations: items as Recommendation[] })
            }
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                recommender_name: '',
              }) as Recommendation
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Recommender name">
                  <Input
                    value={row.recommender_name}
                    onChange={(e) =>
                      setRow({ ...row, recommender_name: e.target.value })
                    }
                  />
                </Field>
                <Field label="Recommender title">
                  <Input
                    value={row.recommender_title ?? ''}
                    onChange={(e) =>
                      setRow({ ...row, recommender_title: e.target.value })
                    }
                  />
                </Field>
                <Field label="Relationship">
                  <Input
                    value={row.relationship ?? ''}
                    onChange={(e) => setRow({ ...row, relationship: e.target.value })}
                  />
                </Field>
                <Field label="Received date">
                  <Input
                    type="date"
                    value={row.received_date ?? ''}
                    onChange={(e) => setRow({ ...row, received_date: e.target.value })}
                  />
                </Field>
                <Field label="Recommendation text" className="md:col-span-2">
                  <Textarea
                    rows={4}
                    value={row.recommendation_text ?? ''}
                    onChange={(e) =>
                      setRow({ ...row, recommendation_text: e.target.value })
                    }
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Social ─────────────────────────────────────────────────── */}
        <TabsContent value="social">
          <ListSection
            title="Social links"
            items={localSections.social ?? []}
            empty="No social links yet."
            onChange={(items) => updateSections({ social: items as SocialLink[] })}
            newItem={() =>
              ({
                id: `tmp_${Date.now()}`,
                profile_id: profile.id,
                platform: '',
                url: '',
              }) as SocialLink
            }
            renderRow={(row, setRow) => (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <Field label="Platform">
                  <Input
                    value={row.platform}
                    onChange={(e) => setRow({ ...row, platform: e.target.value })}
                  />
                </Field>
                <Field label="URL">
                  <Input
                    value={row.url}
                    onChange={(e) => setRow({ ...row, url: e.target.value })}
                  />
                </Field>
              </div>
            )}
          />
        </TabsContent>

        {/* ── Attachments ────────────────────────────────────────────── */}
        <TabsContent value="attachments">
          <Card>
            <CardHeader>
              <CardTitle>Attachments</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-fg-secondary">
                Manage avatars, banners, and uploaded source documents from the
                Profile detail page actions menu. Attachments listed here are
                derived from <code>profile_photo_attachment_id</code> and
                <code>banner_attachment_id</code> on the active profile.
              </p>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {saving ? (
        <div className="text-xs text-fg-muted flex items-center gap-2">
          <Loader2 className="h-3 w-3 animate-spin" /> Saving…
        </div>
      ) : null}

      <ProfileImportDialog
        open={importOpen}
        mode={importMode}
        onOpenChange={setImportOpen}
        targetProfileId={profile.id}
        onImported={(jobId) => {
          setImportOpen(false);
          onImported?.(jobId);
        }}
      />
    </div>
  );
}

// ────────────────────────────────────────────────────────────────────────────
// Helpers
// ────────────────────────────────────────────────────────────────────────────

interface FieldProps {
  label: string;
  error?: string;
  className?: string;
  children: React.ReactNode;
}

function Field({ label, error, className, children }: FieldProps) {
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <Label>{label}</Label>
      {children}
      {error ? <span className="text-xs text-danger">{error}</span> : null}
    </div>
  );
}

interface ListSectionProps<T extends { id: string }> {
  title: string;
  items: T[];
  empty: string;
  onChange: (items: T[]) => void;
  newItem: () => T;
  renderRow: (row: T, setRow: (r: T) => void) => React.ReactNode;
}

function ListSection<T extends { id: string }>({
  title,
  items,
  empty,
  onChange,
  newItem,
  renderRow,
}: ListSectionProps<T>) {
  const update = (idx: number, row: T) => {
    const next = items.slice();
    next[idx] = row;
    onChange(next);
  };
  const remove = (idx: number) => {
    const next = items.slice();
    next.splice(idx, 1);
    onChange(next);
  };
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>{title}</CardTitle>
        <Button
          variant="secondary"
          size="sm"
          leftIcon={<Plus />}
          onClick={() => onChange([...items, newItem()])}
          type="button"
        >
          Add row
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        {items.length === 0 ? (
          <p className="text-sm text-fg-muted">{empty}</p>
        ) : (
          items.map((row, idx) => (
            <div
              key={row.id}
              className="rounded-md border border-border bg-surface p-4 space-y-2"
            >
              <div className="flex justify-end">
                <Button
                  variant="ghost"
                  size="sm"
                  type="button"
                  onClick={() => remove(idx)}
                  aria-label="Remove row"
                  leftIcon={<Trash2 className="h-3.5 w-3.5" />}
                >
                  Remove
                </Button>
              </div>
              {renderRow(row, (next) => update(idx, next))}
            </div>
          ))
        )}
      </CardContent>
    </Card>
  );
}
