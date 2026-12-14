# Core Semantic Classification Framework
**Version:** 0.1 — Working Draft  
**Purpose:** Establish a reliable, extensible semantic foundation for recognizing and organizing personal context.

---

## 1. Purpose and scope

This document defines the initial semantic classification framework used to interpret information expressed in natural language.

Its purpose is to help the system:

1. recognize information explicitly present in an input;
2. distinguish different kinds of things and different semantic roles;
3. preserve relationships and the original meaning of the input;
4. classify information consistently without forcing it into an unsuitable category; and
5. accommodate new information and new types that are not yet represented in the current taxonomy.

This is a **working classification framework**, not a complete catalogue of everything a person may experience or mention.

The categories and examples below are starting points. They are not an exhaustive list and must not be treated as a closed vocabulary.

## 2. Foundational principles

### 2.1 Open-world assumption

The system must assume that the current taxonomy is incomplete.

A person’s life, activities, relationships, interests, responsibilities and circumstances cannot be fully anticipated in advance. New entities, events, domains, attributes, roles and relationships may appear at any time.

Therefore:

- The listed types are known categories, not the only possible categories.
- An item must not be discarded because no existing type fits it.
- An item must not be forced into an inaccurate category merely to complete classification.
- The system may identify and propose a new type or subtype when the input supports it.
- A new proposal must not silently modify the approved taxonomy.

### 2.2 Preserve before classifying

The original input and the relevant text span must be preserved.

If classification is uncertain, retain the information as unclassified or pending review. Do not erase, rewrite or silently omit it.

### 2.3 Separate semantic dimensions

The system must not mix these distinct questions:

- **What is it?** — semantic type.
- **What role does it play here?** — contextual or semantic role.
- **How is it connected to something else?** — relationship.
- **How important is it in this context?** — salience.
- **How certain is the interpretation?** — confidence.
- **Where did the information come from?** — source / provenance.

These dimensions must remain distinct.

### 2.4 Classify meaning, not isolated keywords

A word must not be assigned a type solely because it matches a familiar keyword.

Classification must consider the phrase, sentence, surrounding context and the role the information plays in the described situation.

### 2.5 Do not confuse an instance with a type

A new person, place, activity or project does not automatically require a new semantic type.

- **New instance:** a new example of an existing type.
- **New subtype candidate:** a more specific kind that may warrant a taxonomy extension.
- **Unknown item:** information whose type cannot yet be determined.

The system must distinguish these cases.

---

## 3. Core semantic dimensions

The following dimensions form the initial classification inventory. They are not all members of one flat hierarchy.

### 3.1 Entity types — things that can be referred to

An entity is an identifiable person, organization, place, object or other referable thing.

Initial known types include:

| Type | Definition | Illustrative examples |
|---|---|---|
| `Person` | A human individual | Camille, a parent, a colleague, a neighbour |
| `Organization` | An organized institution, company, association or group | APEC, an employer, a school, an association |
| `Place` | A geographic location or identifiable physical venue | Paris, Lyon, a station, an office |
| `Object` | A physical thing | A phone, a bicycle, a suitcase |
| `Resource` | Something available or used to support an activity or goal | A transport service, a room, a document |
| `Project` | A sustained undertaking with an intended outcome | A career project, a renovation project |

This list is illustrative, not exhaustive. Other entity types may be proposed when justified by actual information.

**Classification guidance**

- Do not create an entity merely because a noun appears in the input.
- Do not treat every abstract noun as an entity.
- Preserve the original expression if the entity type is unclear.
- Do not infer identity, residence, ownership, employment or other facts without evidence.

### 3.2 Event and activity types — things that happen or are done

An event or activity represents something that happens, is happening, is planned, or is to be carried out.

Initial known types include:

| Type | Definition | Illustrative examples |
|---|---|---|
| `Meeting` | A planned or actual interaction between people | A counselling meeting, a team meeting |
| `Workshop` | A structured session for collaborative or practical work | A project review workshop, a pottery workshop |
| `Appointment` | An arranged time to meet or receive a service | A professional appointment |
| `Communication` | An exchange or attempted exchange of information | A phone call, a message, a conversation |
| `Travel` | Movement between locations as an activity or journey | A train journey, a trip |
| `Task` | An action that needs to be completed | Booking tickets, submitting a form |
| `Plan` | An intended course of action or set of future activities | A travel plan, a preparation plan |
| `Celebration` | An event held to mark an occasion | A birthday celebration, an anniversary |
| `LearningActivity` | An activity undertaken to learn or practise | A class, a training session |

These examples do not define the limits of the category. New activities must be retained and classified at the most appropriate supported level.

**Classification guidance**

- Distinguish an event from its participants, location, purpose, subject and attributes.
- Distinguish an activity from an object used during that activity.
- Do not assume that every future action is already a confirmed plan.
- Preserve whether an event is past, current, upcoming, tentative or merely discussed when the input supports that distinction.

### 3.3 Domains — broad areas of life or activity

A domain describes a broad area to which information may relate. It is not the same thing as an entity, event, topic or role.

Possible initial domain examples include:

- Career and professional life
- Personal life
- Family
- Relationships and social life
- Education and learning
- Projects and work
- Finance
- Travel and mobility
- Home and daily life
- Health and wellbeing
- Legal and administrative matters
- Hobbies, interests and recreation

This list is deliberately open. It is not a claim that these are the only domains in a person’s life.

**Classification guidance**

- A domain is a broad contextual dimension, not automatically a node for every keyword.
- One item may relate to more than one domain.
- Do not create a new domain merely because an unfamiliar noun appears.
- Do not force a specific topic or activity to become a domain.
- A domain assignment may remain provisional if the context is insufficient.

### 3.4 Concepts and topics — abstract meanings

Concepts and topics capture abstract subjects or meanings that are not necessarily entities or events.

Illustrative distinctions:

| Concept kind | Meaning | Examples |
|---|---|---|
| `Topic` | What something is about | Career counselling, project review |
| `Purpose` | Why an activity is undertaken | To review a project, to arrange a family reunion |
| `Subject` | What an activity, discussion or task concerns | A project, train tickets, an application |
| `Goal` | An intended outcome | Find a job, complete a project |
| `Preference` | A stated or established liking or choice tendency | Prefers trains, prefers morning meetings |
| `Constraint` | A condition that limits possible choices | A budget limit, a time restriction |

These are distinct semantic meanings. They must not be merged into one generic `Concept` classification when the input supports a more precise interpretation.

### 3.5 Attributes and values — descriptions of something

An attribute describes an entity, event, relationship or other information item. Its value is the particular information supplied.

Initial attribute groups include:

| Attribute group | Illustrative attributes and values |
|---|---|
| Temporal | Date → December 10; Time → 15:30; Duration → two hours |
| Sequence | Ordinal → first, second, next |
| Status | Planned, tentative, confirmed, completed, cancelled |
| Identity | Name, identifier |
| Professional | Occupation, position, seniority |
| Descriptive | Description, characteristics |
| Quantitative | Amount, count, measurement |
| Spatial | Address, coordinates, spatial description |

**Classification guidance**

- Keep attribute and value distinct.
- Do not turn a value such as `15:30` into an independent entity by default.
- Preserve the original expression, including relative time expressions such as “next week”.
- Do not invent a normalized date when the reference date needed to resolve it is unavailable.
- An attribute may be attached to different kinds of records where appropriate.

### 3.6 Semantic and contextual roles — what something does in a particular situation

A role describes how an entity or information item participates in a specific event or context.

Illustrative roles include:

- Participant
- Organizer
- Sender
- Recipient
- Caller
- Contact
- Witness
- Beneficiary
- Owner
- Source
- Destination
- Professional role
- Family role
- Responsible person

Roles are context-dependent. The same person may have different roles in different events.

A person’s professional role (for example, counsellor) is not the same as their role in a particular meeting (for example, participant).

**Classification guidance**

- Do not turn a contextual role into a new person or organization.
- Do not assume a role is permanent.
- Attach the role to the relevant person and context when supported.
- Preserve ambiguity when the input does not establish the role.

### 3.7 Relationships — how items are connected

Relationships express supported connections between entities, events, concepts and other records.

Illustrative relationship vocabulary:

| Relationship | Intended meaning |
|---|---|
| `participates_in` | A person or entity takes part in an event |
| `organized_by` | An event is organized by an entity |
| `works_at` | A person works at an organization |
| `has_professional_role` | A person has a professional role |
| `has_family_relationship` | People have a family relationship |
| `takes_place_at` | An event takes place at a place |
| `located_in` | A place or entity is geographically located in another place |
| `has_purpose` | An event or task has a purpose |
| `concerns` | An event, discussion or task concerns a subject |
| `precedes` | One event occurs before another |
| `follows` | One event follows another |
| `part_of` | An item is part of a larger activity or structure |
| `originates_from` | An event or communication originates from a source or place |

This is an initial vocabulary, not a closed list.

Every relationship definition must specify its meaning, direction, applicable source and target types, and the evidence required to assert it.

Do not create a relationship merely because two items appear in the same sentence.

---

## 4. Cross-cutting metadata

The following information describes the record or the system’s interpretation. It must not be confused with semantic types.

| Metadata | Purpose |
|---|---|
| `source` / `provenance` | Where the information came from |
| `evidence` | The original text or other evidence supporting an interpretation |
| `confidence` | How certain the system is about a particular interpretation |
| `salience` | How important the information is in the current context |
| `temporal_validity` | When the information is or was valid |
| `inference_status` | Whether information is explicit, inferred, hypothesized or unknown |
| `review_status` | Whether an interpretation is accepted, pending or rejected |
| `created_at` / `updated_at` | When the system recorded or updated the record |

**Important distinctions**

- Salience is not semantic type.
- Confidence is not truth.
- An inference is not an explicit user statement.
- Source is not the same as the entity mentioned in the source.
- A low-confidence interpretation must not be presented as an established fact.

---

## 5. Classification procedure

For each input, the system should follow this reasoning sequence. This is a semantic analysis procedure, not a fixed user-facing workflow.

1. **Preserve the input.** Retain the original text and relevant spans.
2. **Recognize mentions.** Identify candidate people, organizations, places, events, activities, concepts, attributes and other information.
3. **Determine semantic type.** Classify each candidate according to its meaning in context, not merely its surface form.
4. **Determine contextual role.** Establish what the item does or represents in the described situation, when supported.
5. **Identify relationships.** Connect items only where the input or established context supports the connection.
6. **Separate explicit information from inference.** Mark what was stated, what was inferred and what remains unknown.
7. **Validate the interpretation.** Check that types, roles and relationships are mutually consistent.
8. **Handle uncertainty or novelty.** Preserve the item and use the extension procedure below rather than forcing a classification.

The system must not skip recognition and jump directly from keywords to graph nodes.

---

## 6. Handling new or unknown information

The taxonomy must support information that has never been encountered before.

Use the following outcomes:

### 6.1 Existing type, new instance

Use an existing type when the meaning fits, even if the specific instance is new.

Example: a previously unseen pottery workshop may still be classified as an instance of `Workshop` or `LearningActivity`, depending on its described meaning.

Do not create a new type merely because the instance is unfamiliar.

### 6.2 Existing parent type, possible new subtype

If an item fits an existing parent category but appears to represent a meaningful new subtype:

- preserve the original expression;
- assign the existing parent type only if that assignment is justified;
- record a proposed subtype separately;
- explain why existing subtypes do not adequately represent it;
- do not silently add the subtype to the approved taxonomy.

### 6.3 No suitable known type

If no existing type is justified:

- preserve the original text span and surrounding context;
- mark the classification as `Unknown` or `Unclassified`;
- record candidate interpretations separately, if useful;
- state what evidence is missing;
- do not discard the information;
- do not force it into the nearest category.

`Unknown` is a valid classification outcome. It is preferable to a confident but incorrect type.

### 6.4 New type proposal

A proposed new type should include:

- proposed name;
- definition;
- original example or evidence;
- parent type, if one is justified;
- distinction from existing types;
- inclusion and exclusion guidance;
- confidence and unresolved questions;
- reason an extension is needed.

A proposal is not an approved taxonomy change.

---

## 7. Taxonomy governance and evolution

The taxonomy is extensible, but its evolution must be controlled.

1. Existing approved definitions must remain stable unless explicitly revised.
2. The system may suggest new types, subtypes, attributes, roles or relationships.
3. Suggestions must be recorded separately from approved definitions.
4. New information must remain available even if its classification is pending.
5. A proposed extension must not silently overwrite, merge or delete an existing type.
6. Any revision must preserve traceability to the previous definition and the reason for change.
7. Existing records must not be destructively reclassified merely because the taxonomy evolves.
8. Reclassification, when needed, must be explicit, traceable and reversible.

The system may learn from new information, but learning does not mean uncontrolled modification of the semantic foundation.

---

## 8. Validation principles

Before accepting a classification, check:

- Is the type supported by the meaning of the original input?
- Has a noun been mistaken for an entity when it is actually a role, attribute, topic or part of an event?
- Has an event been confused with its purpose, subject or participants?
- Has a contextual role been mistaken for a permanent identity?
- Has salience been confused with semantic type?
- Has a relationship been asserted without evidence?
- Has an unknown item been forced into a known category?
- Has any information from the original input been lost?
- Are explicit facts and inferred interpretations distinguishable?

A structurally valid output is not necessarily semantically correct. Validation must check meaning, not just whether the output fits a schema.

---

## 9. Status of this document

This document is **v0.1, an initial working inventory**.

It establishes:

- an open-world approach;
- distinct semantic dimensions;
- initial known types and illustrative examples;
- rules for preserving unknown information;
- a controlled process for proposing taxonomy extensions.

It does **not** yet establish:

- a final exhaustive type hierarchy;
- all subtype definitions;
- all valid source-target combinations for relationships;
- a final Neo4j schema;
- implementation-specific prompts or model configuration.

Those decisions should be made incrementally, based on explicit definitions and review. Do not treat illustrative examples as exhaustive rules.
