"""
Dream-to-Scholarship Intelligence - Pydantic Schemas

Schemas for the 7-module product experience:
1. My Dream & Profile
2. Country & Career Research
3. University Pathways
4. Scholarship Research
5. Scholarship Success Research Library
6. Preparation Analysis
7. My Scholarship Pathway
"""

from datetime import date, datetime
from enum import Enum
from typing import Any, Optional, List, Dict, Literal, Union
from pydantic import BaseModel, Field, HttpUrl, EmailStr, validator
from uuid import UUID, uuid4


# =============================================================================
# ENUMS AND CONSTANTS
# =============================================================================

class ProvenanceType(str, Enum):
    """Source of student profile data."""
    STUDENT_PROVIDED = "student_provided"
    OFFICIALLY_VERIFIED = "officially_verified"
    IMPORTED = "imported"
    DERIVED = "derived"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class AssessmentStatus(str, Enum):
    """Preparation analysis assessment statuses."""
    MEETS = "meets"
    DOES_NOT_MEET = "does_not_meet"
    NEEDS_ASSESSMENT = "needs_assessment"
    NOT_DISCLOSED = "not_disclosed"
    OPTIONAL_DEVELOPMENT = "optional_development"
    NOT_APPLICABLE = "not_applicable"


class EvidenceClass(str, Enum):
    """Research evidence classification."""
    OFFICIALLY_CONFIRMED = "officially_confirmed"
    RESEARCH_BACKED_GUIDANCE = "research_backed_guidance"
    HISTORICAL_OBSERVATION = "historical_observation"
    NOT_DISCLOSED_OR_UNKNOWN = "not_disclosed_or_unknown"


class GuideCategory(str, Enum):
    """Scholarship Success Research Library categories."""
    SCHOLARSHIP_FUNDAMENTALS = "scholarship_fundamentals"
    PROFILE_BUILDING = "profile_building"
    APPLICATION_DOCUMENTS = "application_documents"
    EXAMS_ASSESSMENTS = "exams_assessments"
    SELECTION_CRITERIA = "selection_criteria"
    AWARDEE_RESEARCH = "awardee_research"
    COUNTRY_SCHOLARSHIP_GUIDES = "country_scholarship_guides"
    APPLICATION_STRATEGY = "application_strategy"


class GuideSubcategory(str, Enum):
    """Research library subcategories."""
    # Scholarship Fundamentals
    SCHOLARSHIP_TYPES = "scholarship_types"
    FUNDING_MODELS = "funding_models"
    APPLICATION_CYCLES = "application_cycles"
    # Profile Building
    ACADEMIC_EXCELLENCE = "academic_excellence"
    RESEARCH_EXPERIENCE = "research_experience"
    LEADERSHIP_VOLUNTEERING = "leadership_volunteering"
    # Application Documents
    SOP_PERSONAL_STATEMENT = "sop_personal_statement"
    MOTIVATION_LETTER = "motivation_letter"
    CV_RESUME = "cv_resume"
    RECOMMENDATION_LETTERS = "recommendation_letters"
    SCHOLARSHIP_ESSAYS = "scholarship_essays"
    RESEARCH_PROPOSAL = "research_proposal"
    STUDY_PLAN = "study_plan"
    PORTFOLIO = "portfolio"
    # Exams & Assessments
    LANGUAGE_TESTS = "language_tests"
    SUBJECT_APTITUDE_TESTS = "subject_aptitude_tests"
    INTERVIEWS = "interviews"
    RESEARCH_PRESENTATIONS = "research_presentations"
    # Selection Criteria
    SELECTION_STAGES = "selection_stages"
    PUBLISHED_RUBRICS = "published_rubrics"
    # Awardee Research
    CASE_STUDIES = "case_studies"
    PATTERN_ANALYSIS = "pattern_analysis"
    # Country/Scholarship Guides
    COUNTRY_SPECIFIC = "country_specific"
    SCHOLARSHIP_SPECIFIC = "scholarship_specific"
    # Application Strategy
    COMMON_MISTAKES = "common_mistakes"
    SUBMISSION_QUALITY = "submission_quality"
    OFFER_ACCEPTANCE = "offer_acceptance"
    VISA_PREPARATION = "visa_preparation"
    PRE_DEPARTURE = "pre_departure"
    RENEWAL_COMPLIANCE = "renewal_compliance"


class DegreeLevel(str, Enum):
    """Degree levels."""
    BACHELOR = "bachelor"
    MASTER = "master"
    PHD = "phd"
    POSTDOC = "postdoc"
    OTHER = "other"


class IntakeSeason(str, Enum):
    """Academic intake seasons."""
    FALL = "fall"
    SPRING = "spring"
    SUMMER = "summer"
    ROLLING = "rolling"
    ANY = "any"


class CareerSector(str, Enum):
    """Career sectors."""
    TECHNOLOGY = "technology"
    RESEARCH = "research"
    ACADEMIA = "academia"
    HEALTHCARE = "healthcare"
    ENGINEERING = "engineering"
    BUSINESS = "business"
    ARTS_HUMANITIES = "arts_humanities"
    SOCIAL_SCIENCES = "social_sciences"
    NATURAL_SCIENCES = "natural_sciences"
    INTERDISCIPLINARY = "interdisciplinary"
    OTHER = "other"


# =============================================================================
# MODULE 1: MY DREAM & PROFILE
# =============================================================================

class AcademicHistoryEntry(BaseModel):
    """Single academic history entry."""
    degree: str
    field_of_study: str
    institution: str
    country: str
    graduation_year: int
    gpa: Optional[float] = None
    grading_scale: Optional[str] = None  # e.g., "4.0", "5.0", "percentage", "CGPA"
    honors: Optional[List[str]] = None
    provenance: ProvenanceType = ProvenanceType.STUDENT_PROVIDED
    verified_at: Optional[datetime] = None
    verification_source: Optional[str] = None


class LanguageProficiency(BaseModel):
    """Language proficiency entry."""
    language: str
    test_name: Optional[str] = None  # e.g., "IELTS", "TOEFL", "CEFR"
    score: Optional[str] = None
    test_date: Optional[date] = None
    proficiency_level: Optional[str] = None  # e.g., "C1", "native", "fluent"
    provenance: ProvenanceType = ProvenanceType.STUDENT_PROVIDED


class ResearchExperience(BaseModel):
    """Research experience entry."""
    title: str
    institution: str
    country: str
    start_date: date
    end_date: Optional[date] = None
    description: str
    supervisor: Optional[str] = None
    publications: Optional[List[str]] = None
    provenance: ProvenanceType = ProvenanceType.STUDENT_PROVIDED


class WorkExperience(BaseModel):
    """Work/internship experience entry."""
    role: str
    organization: str
    country: str
    start_date: date
    end_date: Optional[date] = None
    description: str
    sector: Optional[CareerSector] = None
    provenance: ProvenanceType = ProvenanceType.STUDENT_PROVIDED


class DreamProfileExtension(BaseModel):
    """
    Extension to existing student_profiles for Dream-to-Scholarship.
    Versioned to allow future evolution.
    """
    version: int = 1
    # Dream & Goals
    target_degree: Optional[DegreeLevel] = None
    target_field_of_study: Optional[str] = None
    target_specialization: Optional[str] = None
    preferred_intake: Optional[IntakeSeason] = IntakeSeason.ANY
    target_start_year: Optional[int] = None
    
    # Career Goals
    career_goals: Optional[str] = None
    preferred_sectors: List[CareerSector] = []
    target_job_roles: List[str] = []
    
    # Country Preferences
    preferred_countries: List[str] = []
    country_constraints: Dict[str, str] = {}  # country -> constraint reason
    excluded_countries: List[str] = []
    
    # Budget & Funding
    max_tuition_budget_usd: Optional[float] = None
    max_living_cost_budget_usd_per_year: Optional[float] = None
    funding_needs: List[str] = []  # e.g., "full_tuition", "stipend", "travel", "family"
    has_personal_funds: Optional[bool] = None
    personal_funds_amount_usd: Optional[float] = None
    
    # Preparation Status
    preparation_timeline_months: Optional[int] = None
    documents_ready: Dict[str, bool] = {}  # document_type -> ready
    tests_scheduled: Dict[str, date] = {}  # test_name -> date
    applications_in_progress: List[str] = []  # scholarship/programme IDs
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    last_reviewed_at: Optional[datetime] = None
    completeness_score: Optional[float] = None  # 0-100


class DreamProfileResponse(BaseModel):
    """Combined student profile + dream extension for API response."""
    # Base student profile fields (from existing student_profiles)
    id: UUID
    user_id: UUID
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    nationality: Optional[str] = None
    residency_country: Optional[str] = None
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    
    # Academic
    academic_history: List[AcademicHistoryEntry] = []
    language_proficiency: List[LanguageProficiency] = []
    research_experience: List[ResearchExperience] = []
    work_experience: List[WorkExperience] = []
    publications: List[str] = []
    projects: List[str] = []
    leadership_volunteering: List[str] = []
    
    # Dream extension
    dream_extension: Optional[DreamProfileExtension] = None


# =============================================================================
# MODULE 2: COUNTRY & CAREER RESEARCH
# =============================================================================

class CountryEducationSystem(BaseModel):
    """Education system information for a country."""
    degree_structure: Dict[str, str]  # level -> description
    academic_calendar: str
    language_of_instruction: List[str]
    recognition_of_foreign_degrees: str
    quality_assurance_body: Optional[str] = None


class CountryCareerLandscape(BaseModel):
    """Career landscape for a country."""
    key_industries: List[str]
    growth_sectors: List[str]
    skill_shortages: List[str]
    average_salaries: Dict[str, float]  # role -> annual USD
    work_permit_difficulty: Literal["easy", "moderate", "difficult", "very_difficult"]
    post_study_work_duration_months: Optional[int] = None
    permanent_residency_pathway: Optional[str] = None


class CountryCostStructure(BaseModel):
    """Cost structure for international students."""
    tuition_range_usd_per_year: Dict[str, float]  # degree_level -> (min, max)
    living_cost_usd_per_month: float
    health_insurance_usd_per_year: Optional[float] = None
    visa_fees_usd: Optional[float] = None
    deposit_requirements_usd: Optional[float] = None
    total_estimated_first_year_usd: Optional[float] = None


class CountryProfile(BaseModel):
    """Complete country research profile."""
    country_code: str
    country_name: str
    region: str
    
    # Education
    education_system: CountryEducationSystem
    top_universities: List[Dict[str, Any]] = []  # {name, ranking, strengths}
    
    # Career
    career_landscape: CountryCareerLandscape
    
    # Costs
    cost_structure: CountryCostStructure
    
    # Immigration
    student_visa_requirements: List[str]
    work_rights_during_study: str
    post_study_options: List[str]
    immigration_policy_stability: Literal["stable", "changing", "uncertain"]
    
    # Practical
    language_barrier_level: Literal["low", "moderate", "high"]
    climate: Optional[str] = None
    safety_index: Optional[float] = None
    housing_availability: Literal["easy", "moderate", "difficult"]
    student_support_services: List[str] = []
    
    # Scholarship Landscape
    scholarship_availability: Literal["abundant", "moderate", "limited", "rare"]
    major_scholarship_programs: List[str] = []
    avg_funding_coverage: Optional[str] = None  # e.g., "full_tuition_plus_stipend"
    
    # Evidence
    source_references: List[Dict[str, str]] = []  # {claim, source_url, date_accessed}
    last_updated: datetime = Field(default_factory=datetime.utcnow)
    confidence_score: float = 1.0  # 0-1


class CareerPathway(BaseModel):
    """Career pathway research."""
    career_name: str
    sector: CareerSector
    typical_roles: List[str]
    required_skills: List[str]
    academic_requirements: List[str]
    experience_requirements: str
    certifications: List[str] = []
    geographic_hubs: List[str] = []
    salary_ranges: Dict[str, float] = {}  # location -> annual USD
    growth_outlook: Literal["growing", "stable", "declining"]
    work_authorization_notes: Optional[str] = None
    language_requirements: List[str] = []
    source_references: List[Dict[str, str]] = []


# =============================================================================
# MODULE 3: UNIVERSITY PATHWAYS
# =============================================================================

class UniversityProgramme(BaseModel):
    """University programme details."""
    programme_id: str
    university_id: str
    university_name: str
    university_country: str
    official_programme_name: str
    degree_level: DegreeLevel
    field_of_study: str
    specialization: Optional[str] = None
    duration_months: int
    intake_seasons: List[IntakeSeason]
    campus: Optional[str] = None
    
    # Admissions
    academic_prerequisites: List[str]
    language_requirements: List[Dict[str, str]]  # {test, minimum_score}
    gpa_requirement: Optional[float] = None
    additional_requirements: List[str] = []
    
    # Curriculum
    core_modules: List[str] = []
    elective_modules: List[str] = []
    research_components: List[str] = []
    internship_opportunities: List[str] = []
    industry_partnerships: List[str] = []
    
    # Costs
    tuition_fees_usd_per_year: Optional[float] = None
    compulsory_fees_usd_per_year: Optional[float] = None
    estimated_total_cost_usd: Optional[float] = None
    
    # Research & Faculty
    research_groups: List[str] = []
    notable_faculty: List[str] = []
    facilities: List[str] = []
    
    # Scholarships
    linked_scholarship_ids: List[int] = []
    university_specific_scholarships: List[str] = []
    
    # Application
    application_deadline: Optional[date] = None
    application_portal_url: Optional[HttpUrl] = None
    required_documents: List[str] = []
    contact_email: Optional[EmailStr] = None
    
    # Evidence
    official_source_url: HttpUrl
    source_retrieval_date: date
    confidence_score: float = 1.0


# =============================================================================
# MODULE 4: SCHOLARSHIP RESEARCH
# =============================================================================

class ScholarshipFundingBreakdown(BaseModel):
    """Detailed funding breakdown."""
    tuition_coverage: Literal["full", "partial", "none", "percentage"]
    tuition_percentage: Optional[int] = None  # if partial
    stipend_amount_usd_per_month: Optional[float] = None
    stipend_frequency: Optional[Literal["monthly", "quarterly", "annual", "lump_sum"]] = None
    accommodation_allowance_usd_per_month: Optional[float] = None
    travel_allowance_usd: Optional[float] = None
    health_insurance_coverage: Literal["full", "partial", "none"]
    family_allowance_usd_per_month: Optional[float] = None
    research_grant_usd: Optional[float] = None
    conference_travel_usd: Optional[float] = None
    other_benefits: List[str] = []
    uncovered_costs_estimate_usd: Optional[float] = None


class ScholarshipSelectionProcess(BaseModel):
    """Selection process details."""
    stages: List[str]  # e.g., ["document_screening", "interview", "presentation"]
    published_criteria: Dict[str, float] = {}  # criterion -> weight
    interview_format: Optional[str] = None
    requires_research_proposal: bool = False
    requires_presentation: bool = False
    panel_composition: Optional[str] = None


class ScholarshipResearchEnrichment(BaseModel):
    """Enriched scholarship data for research module."""
    # Links to canonical scholarship
    canonical_scholarship_id: int
    
    # Enriched fields
    provider: str
    host_institution: Optional[str] = None
    eligible_nationalities: List[str] = []
    bangladesh_eligible: bool = False
    
    # Academic criteria
    degree_levels: List[DegreeLevel] = []
    eligible_fields: List[str] = []
    minimum_gpa: Optional[float] = None
    age_limit: Optional[int] = None
    work_experience_required: Optional[str] = None
    research_experience_required: bool = False
    
    # Language
    language_requirements: List[Dict[str, str]] = []
    
    # Application
    application_route: str  # e.g., "university_portal", "provider_portal", "embassy"
    application_url: Optional[HttpUrl] = None
    deadline: Optional[date] = None
    deadline_timezone: str = "UTC"
    intake: Optional[IntakeSeason] = None
    
    # Funding
    funding_breakdown: ScholarshipFundingBreakdown
    duration_months: Optional[int] = None
    renewal_rules: Optional[str] = None
    continuation_obligations: List[str] = []
    
    # Selection
    selection_process: ScholarshipSelectionProcess
    limitations: List[str] = []
    
    # Evidence
    source_evidence: List[Dict[str, str]] = []
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    last_verified: Optional[date] = None


# =============================================================================
# MODULE 5: SCHOLARSHIP SUCCESS RESEARCH LIBRARY
# =============================================================================

class GuideCitation(BaseModel):
    """Section-level citation for research guides."""
    claim_text: str
    source_title: str
    source_publisher: str
    source_url: HttpUrl
    source_tier: Literal[1, 2, 3]
    publication_date: Optional[date] = None
    access_date: date = Field(default_factory=date.today)
    effective_date: Optional[date] = None
    evidence_class: EvidenceClass
    confidence: float = 1.0  # 0-1
    conflicting_evidence: Optional[str] = None


class GuideChecklistItem(BaseModel):
    """Checklist item for a guide."""
    item_text: str
    is_mandatory: bool = True
    related_requirement: Optional[str] = None
    completed: bool = False


class ResearchGuide(BaseModel):
    """Research guide for Scholarship Success Research Library."""
    guide_id: str  # stable ID, e.g., "SG-001"
    slug: str  # URL-friendly, e.g., "writing-winning-sop"
    title: str
    category: GuideCategory
    subcategory: GuideSubcategory
    
    # Applicability
    applicable_degree_levels: List[DegreeLevel] = []
    applicable_fields: List[str] = []
    applicable_countries: List[str] = []
    applicable_scholarship_providers: List[str] = []
    target_audience: str
    prerequisites: List[str] = []
    
    # Learning objectives
    learning_objectives: List[str] = []
    
    # Content
    detailed_guidance: str  # Markdown
    step_by_step_actions: List[str] = []
    official_requirements: str = ""  # Separated from research advice
    research_advice: str = ""  # Clearly labeled
    historical_observations: str = ""  # Clearly labeled
    
    # Checklist
    checklist: List[GuideChecklistItem] = []
    
    # Cross-references
    related_guide_ids: List[str] = []
    related_scholarship_ids: List[int] = []
    
    # Citations (section-level)
    citations: List[GuideCitation] = []
    
    # Metadata
    version: int = 1
    source_date: Optional[date] = None
    verification_date: Optional[date] = None
    reviewer_status: Literal["draft", "under_review", "approved", "published", "archived"] = "draft"
    reviewer_id: Optional[UUID] = None
    review_notes: Optional[str] = None
    freshness_state: Literal["current", "needs_review", "outdated", "archived"] = "current"
    next_review_date: Optional[date] = None
    conflict_notes: Optional[str] = None
    uncertainty_notes: Optional[str] = None
    
    # Audit
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    created_by: Optional[UUID] = None


# =============================================================================
# MODULE 6: PREPARATION ANALYSIS
# =============================================================================

class RequirementGap(BaseModel):
    """Single requirement gap in preparation analysis."""
    requirement_id: str
    requirement_text: str
    requirement_type: Literal["eligibility", "document", "academic", "language", "experience", "other"]
    mandatory: bool
    
    # Student evidence
    student_fact: Optional[str] = None
    student_provenance: Optional[ProvenanceType] = None
    
    # Assessment
    assessment_status: AssessmentStatus
    explanation: str
    evidence_source: Optional[str] = None
    evidence_url: Optional[HttpUrl] = None
    
    # Actions
    recommended_next_action: str
    related_guide_ids: List[str] = []
    deadline: Optional[date] = None
    dependencies: List[str] = []  # other requirement_ids


class PreparationAnalysis(BaseModel):
    """Complete preparation analysis for a student against a scholarship/programme."""
    analysis_id: UUID = Field(default_factory=uuid4)
    student_profile_id: UUID
    target_type: Literal["scholarship", "programme", "visa"]
    target_id: Union[int, str]  # scholarship_id or programme_id
    
    # Overall
    overall_readiness: float = 0.0  # 0-100
    mandatory_blockers: int = 0
    missing_information_count: int = 0
    missing_documents_count: int = 0
    optional_improvements_count: int = 0
    undisclosed_criteria_count: int = 0
    
    # Detailed gaps
    gaps: List[RequirementGap] = []
    
    # Summary by category
    gaps_by_type: Dict[str, int] = {}
    
    # Metadata
    analyzed_at: datetime = Field(default_factory=datetime.utcnow)
    analyzer_version: str = "1.0"
    confidence: float = 1.0


# =============================================================================
# MODULE 7: MY SCHOLARSHIP PATHWAY
# =============================================================================

class PathwayMilestone(BaseModel):
    """Single milestone in the scholarship pathway."""
    milestone_id: str
    title: str
    description: str
    milestone_type: Literal["research", "preparation", "document", "application", "decision", "post_award"]
    target_date: Optional[date] = None
    completed: bool = False
    completed_at: Optional[datetime] = None
    dependencies: List[str] = []  # other milestone_ids
    related_guide_ids: List[str] = []
    related_document_ids: List[str] = []
    related_scholarship_ids: List[int] = []


class PathwayRecommendation(BaseModel):
    """Single recommendation in the pathway."""
    recommendation_id: str
    recommendation_type: Literal["country", "university", "programme", "scholarship", "guide", "action"]
    title: str
    description: str
    rationale: str  # Why suggested
    evidence_summary: str  # What evidence supports it
    unknown_factors: List[str] = []  # What is unknown
    addresses_requirement: Optional[str] = None
    next_action: str
    priority: Literal["critical", "high", "medium", "low"]
    estimated_effort_hours: Optional[float] = None


class ScholarshipPathway(BaseModel):
    """Complete personalized scholarship pathway."""
    pathway_id: UUID = Field(default_factory=uuid4)
    student_profile_id: UUID
    dream_profile_id: Optional[UUID] = None
    
    # Selections (with explanations)
    selected_countries: List[Dict[str, Any]] = []  # {country_code, rationale, evidence}
    selected_programmes: List[Dict[str, Any]] = []  # {programme_id, rationale, evidence}
    selected_scholarships: List[Dict[str, Any]] = []  # {scholarship_id, rationale, evidence}
    
    # Preparation
    preparation_gaps: List[RequirementGap] = []
    preparation_actions: List[PathwayRecommendation] = []
    document_tasks: List[Dict[str, Any]] = []  # {document, status, deadline}
    
    # Timeline
    milestones: List[PathwayMilestone] = []
    application_deadlines: List[Dict[str, Any]] = []  # {target, deadline, status}
    
    # Progress
    overall_progress: float = 0.0  # 0-100
    milestones_completed: int = 0
    milestones_total: int = 0
    applications_submitted: int = 0
    applications_pending: int = 0
    offers_received: int = 0
    
    # Integration
    application_planner_workspace_id: Optional[UUID] = None
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    last_reviewed_at: Optional[datetime] = None
    status: Literal["draft", "active", "paused", "completed", "archived"] = "draft"


# =============================================================================
# API REQUEST/RESPONSE MODELS
# =============================================================================

class DreamProfileCreateRequest(BaseModel):
    """Request to create/update dream profile."""
    dream_extension: DreamProfileExtension
    # Also accept base profile updates
    academic_history: Optional[List[AcademicHistoryEntry]] = None
    language_proficiency: Optional[List[LanguageProficiency]] = None
    research_experience: Optional[List[ResearchExperience]] = None
    work_experience: Optional[List[WorkExperience]] = None


class CountryResearchRequest(BaseModel):
    """Request for country research."""
    country_codes: List[str]
    target_field: Optional[str] = None
    target_degree: Optional[DegreeLevel] = None


class UniversityResearchRequest(BaseModel):
    """Request for university/programme research."""
    country_codes: List[str]
    field_of_study: str
    degree_level: DegreeLevel
    specialization: Optional[str] = None
    max_tuition_usd: Optional[float] = None


class ScholarshipResearchRequest(BaseModel):
    """Request for scholarship research."""
    canonical_scholarship_ids: Optional[List[int]] = None
    country_codes: Optional[List[str]] = None
    degree_levels: Optional[List[DegreeLevel]] = None
    fields: Optional[List[str]] = None
    bangladesh_eligible_only: bool = False
    funding_type: Optional[Literal["full", "partial", "any"]] = None


class PreparationAnalysisRequest(BaseModel):
    """Request for preparation analysis."""
    student_profile_id: UUID
    target_type: Literal["scholarship", "programme", "visa"]
    target_id: Union[int, str]


class PathwayCreateRequest(BaseModel):
    """Request to create a scholarship pathway."""
    student_profile_id: UUID
    dream_profile_id: Optional[UUID] = None
    selected_countries: List[str] = []
    selected_programme_ids: List[str] = []
    selected_scholarship_ids: List[int] = []


# Import Union at the top for use in models
from typing import Union