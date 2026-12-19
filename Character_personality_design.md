# Character Personality Design

Companion to [Relationship System Design](Relationship_system_design.md).

**Preferences determine what a character wants. Feelings describe how they
experience what happens. Relationships reflect what those experiences mean to
them over time.**

Giving someone a gift should not automatically award five affection points.
Does the recipient like the gift? Did they want it? Did the giver remember
something important? Is the recipient comfortable accepting it from this
person, in this setting, at this moment?

This proposal describes how to answer those questions and translate the
answers into emotional responses, memories and relationship changes. The
numbers are examples for playtesting, not descriptions of implemented features.

- [How interactions earn points](#10-interaction-evaluation-and-point-calculation)
- [Worked example: three surprise parties](#16-worked-example-three-surprise-parties)
- [Recommended starting system](#17-recommended-starting-system)
- [Character Studio integration](#18-character-studio-integration)
- [Using an LLM as the interaction judge](#19-using-an-llm-as-the-interaction-judge)

## 1. System architecture

| Layer | Question | Rate of change |
| --- | --- | --- |
| Personality | Who am I? | Very slow |
| Preferences | What do I like and dislike? | Slow |
| Needs | What do I currently want or lack? | Continuous |
| Feelings | What am I experiencing right now? | Rapid |
| Relationships | How do I feel about specific individuals over time? | Moderate |
| Memories | Why do I feel that way? | Persistent |

```text
Personality and preferences ----+
Current needs and feelings -----+
Action and circumstances -------+--> Interaction evaluation
Relationship and expectations --+             |
Relevant memories --------------+             v
                                     Emotional response
                                              |
                          +-------------------+-------------------+
                          v                   v                   v
                   Updated feelings    Relationship changes    Memories
                          |                   |                   |
                          +-------------------+-------------------+
                                              v
                                   Future character behavior
```

Evaluate the experience separately for each participant. The giver may feel
proud of a thoughtful gesture while the recipient feels exposed by the public
attention. Neither reaction determines the other.

## 2. Personality parameters

Personality describes a character's baseline tendencies. Each scale runs from
-100 to +100. Neither extreme is inherently better.

| Parameter | -100 | +100 | Influences |
| --- | --- | --- | --- |
| Sociability | Solitary | Highly social | Desire for interaction |
| Emotional Sensitivity | Thick-skinned | Highly sensitive | Magnitude of emotional reactions |
| Emotional Stability | Volatile | Composed | Emotional fluctuations and recovery |
| Empathy | Detached | Deeply empathetic | Response to others' emotions |
| Openness | Traditional | Experimental | Receptiveness to unfamiliar experiences |
| Confidence | Insecure | Self-assured | Response to criticism and rejection |
| Independence | Dependent | Self-reliant | Desire for assistance and autonomy |
| Assertiveness | Passive | Forceful | Willingness to press one's preferences |
| Agreeableness | Confrontational | Accommodating | Conflict avoidance and compromise |
| Patience | Impatient | Patient | Tolerance for frustration |
| Optimism | Pessimistic | Optimistic | Interpretation of ambiguous events |
| Impulsiveness | Deliberate | Impulsive | Acting on immediate feelings |
| Forgiveness | Grudge-holding | Forgiving | Recovery from grievances |
| Curiosity | Uninterested | Inquisitive | Desire to learn and explore |
| Pride | Humble | Proud | Response to status, praise and embarrassment |
| Self-Control | Unrestrained | Disciplined | Ability to resist immediate impulses |

### Personality versus relationship dynamics

Personality belongs to the individual. A [relationship dynamic](Relationship_system_design.md#2-relationship-dynamics)
describes how that individual behaves with someone specific. Consider an
assertive character:

| Scope | Assertiveness |
| --- | ---: |
| Inherent tendency | +80 |
| Around their employer | -30 |
| Around their best friend | +45 |
| Around their younger sibling | +90 |
| Around someone they admire | +10 |

The contextual scores describe behavior in those relationships, not five
different personalities.

## 3. Character preferences

Use an extensible collection of preferences rather than a fixed list of
attributes. Each preference has several independent properties.

| Property | Range | Meaning |
| --- | --- | --- |
| Preference | -100 to +100 | How much the character likes or dislikes it |
| Importance | 0 to 100 | How much it matters to them |
| Familiarity | 0 to 100 | How much experience they have with it |
| Flexibility | 0 to 100 | How open they are to changing their opinion |
| Satiation | 0 to 100 | How much recent exposure has satisfied their appetite for it |
| Privacy | 0 to 100 | How reluctant they are to disclose it |

### Preference scale

| Score | Classification |
| --- | --- |
| -100 to -81 | Absolutely hates |
| -80 to -61 | Strongly dislikes |
| -60 to -41 | Dislikes |
| -40 to -21 | Would rather avoid |
| -20 to -1 | Slightly dislikes |
| 0 | Indifferent |
| +1 to +20 | Slightly enjoys |
| +21 to +40 | Prefers |
| +41 to +60 | Likes |
| +61 to +80 | Strongly enjoys |
| +81 to +100 | Loves |

**Unknown is not zero.** Someone who has never tried an activity may not
have formed an opinion. Someone else may enjoy it but keep that fact private.

### Example preference profile

| Preference | Score | Importance | Flexibility | Privacy |
| --- | ---: | ---: | ---: | ---: |
| Chocolate | +90 | 20 | 30 | 0 |
| Hiking | +75 | 65 | 40 | 0 |
| Formal parties | -55 | 25 | 60 | 0 |
| Public speaking | -85 | 80 | 35 | 20 |
| Being complimented | +80 | 70 | 20 | 35 |
| Public affection | -60 | 75 | 25 | 30 |
| Intellectual conversation | +95 | 90 | 10 | 0 |
| Practical jokes | +60 | 35 | 75 | 0 |
| Being interrupted | -80 | 85 | 15 | 0 |
| Spending time alone | +70 | 80 | 25 | 10 |

A character can love chocolate without considering it important to a
relationship. Intellectual conversation, on the other hand, might be central
to what they want from a close companion.

## 4. Preference categories

Organize preferences into categories and subcategories. A single interaction
can involve multiple preferences: a surprise dinner might involve food,
company, attention, spontaneity and the setting.

### Material preferences

These influence gift giving, environmental satisfaction and activity selection.

| Category | Examples |
| --- | --- |
| Food | Chocolate, seafood, spicy food, vegetables |
| Beverages | Coffee, tea, juice, sparkling water |
| Clothing | Formal, casual, athletic, colorful |
| Gifts | Practical, sentimental, expensive, handmade |
| Environment | Mountains, beaches, cities, forests |
| Aesthetics | Minimalist, luxurious, rustic, modern |
| Entertainment | Comedy, documentaries, mysteries, fantasy |
| Music | Classical, rock, jazz, electronic |

### Activity preferences

Activity preferences influence both the decision to accept an invitation and
the experience of participating.

| Category | Examples |
| --- | --- |
| Physical | Running, hiking, swimming, dancing |
| Intellectual | Reading, debating, puzzles, studying |
| Creative | Painting, cooking, writing, photography |
| Recreational | Gaming, movies, shopping, sightseeing |
| Social | Parties, dinners, festivals, group outings |
| Relaxation | Napping, lounging, quiet walks |
| Adventure | Traveling, exploring, spontaneous trips |
| Productive | Building, repairing, organizing, gardening |
| Competitive | Sports, contests, wagers, strategy games |

### Social interaction preferences

Two characters can both value companionship while preferring entirely
different ways of spending time together.

| Preference | What the character enjoys or welcomes |
| --- | --- |
| Small Talk | Casual conversation |
| Deep Conversation | Meaningful personal discussions |
| Intellectual Debate | Exchanging and challenging ideas |
| Humor | Jokes and amusing interactions |
| Teasing | Playful personal remarks |
| Sarcasm | Dry or ironic humor |
| Compliments | Positive verbal recognition |
| Attention | Being the focus of another person |
| Public Attention | Being noticed by a group |
| Personal Questions | Discussing personal matters |
| Spontaneity | Unexpected interactions |
| Competition | Competing with others |
| Collaboration | Accomplishing things together |
| Gossip | Discussing other people |
| Silence | Quiet companionship |
| Advice | Receiving guidance |
| Surprises | Unexpected gestures |
| Traditions | Recurring shared routines |
| Hosting | Entertaining other people |
| Group Size | One-on-one interactions versus groups |

### Interpersonal trait preferences

Track what the character appreciates in others separately from their own traits.
One introvert might prefer outgoing companions who initiate conversations.
Another might find constant conversation exhausting. Similarity alone does not
determine compatibility.

| Trait | Examples of behavior |
| --- | --- |
| Intelligence | Offers insight, draws clever connections |
| Confidence | Makes decisions with assurance |
| Kindness | Shows compassion and consideration |
| Honesty | Speaks truthfully and openly |
| Ambition | Works toward demanding goals |
| Humor | Makes others laugh |
| Independence | Handles problems autonomously |
| Reliability | Follows through consistently |
| Courage | Takes risks when it matters |
| Sensitivity | Notices emotional cues |
| Assertiveness | Takes charge |
| Humility | Accepts credit modestly |
| Creativity | Finds imaginative solutions |
| Generosity | Shares time or resources |
| Loyalty | Stands by others |
| Maturity | Takes responsibility and regulates emotions |
| Mischievousness | Plays tricks and introduces surprises |
| Adventurousness | Seeks unfamiliar experiences |
| Competitiveness | Strives to win |
| Mysteriousness | Keeps personal matters private |

### Emotional and affection preferences

Track each form of care independently rather than selecting a single favorite.

| Preference | Description |
| --- | --- |
| Words of Affirmation | Praise, encouragement and reassurance |
| Quality Time | Someone's undivided attention |
| Acts of Service | Voluntary help |
| Gift Giving | Meaningful objects or gestures |
| Physical Affection | Welcome hugs, handholding and other appropriate affection |
| Emotional Support | Being listened to and understood |
| Practical Support | Receiving solutions to problems |
| Protection | Someone looking out for one's well-being |
| Recognition | Acknowledgment of achievements |
| Reassurance | Confirmation of one's value or security |
| Personal Space | Respect for independence and privacy |
| Shared Experiences | Creating meaningful memories together |
| Playful Affection | Expressing closeness through jokes and teasing |
| Vulnerability | Sharing insecurities and personal feelings |

Distinguish giving from receiving. A character may enjoy buying presents but
feel uncomfortable accepting them. A sincere attempt to show affection can
miss what the recipient actually wants.

| Form of care | Enjoys giving | Enjoys receiving |
| --- | ---: | ---: |
| Compliments | +30 | +90 |
| Gifts | +85 | -20 |
| Practical assistance | +95 | +40 |
| Emotional reassurance | +20 | +80 |
| Physical affection | +60 | +65 |
| Quality time | +90 | +95 |

### Values and principles

Values generally carry more weight than everyday tastes when evaluating
Respect, Trust and Resentment.

| Value | What the character prioritizes |
| --- | --- |
| Honesty | Truthfulness and transparency |
| Loyalty | Standing by others |
| Justice | Fairness and accountability |
| Compassion | Minimizing suffering |
| Freedom | Individual choice and autonomy |
| Security | Stability and safety |
| Achievement | Success and accomplishment |
| Family | Maintaining family connections |
| Tradition | Established customs |
| Adventure | Novelty and exploration |
| Knowledge | Learning and understanding |
| Wealth | Financial resources |
| Status | Social standing and recognition |
| Privacy | Personal boundaries |
| Responsibility | Fulfilling obligations |
| Equality | Equal treatment and opportunity |
| Self-improvement | Personal growth |
| Community | Collective well-being |

For example, observers who witness the same lie might judge the speaker
differently depending on their values and how they interpret the motive.

| Observer | Respect change | Trust change | Resentment change |
| --- | ---: | ---: | ---: |
| Honesty is a core principle | -15 | -18 | +10 |
| Honesty is moderately important | -6 | -8 | +3 |
| Pragmatic and results-oriented | -2 | -4 | 0 |
| Approves of this particular protective lie | +3 | +2 | 0 |

## 5. Preferences versus personal boundaries

A preference describes enjoyment. A boundary describes what is acceptable.
Evaluate boundaries separately from preference scores.

| Classification | Meaning |
| --- | --- |
| Desired | Actively wants the interaction |
| Welcome | Generally receptive |
| Conditional | Acceptable under certain circumstances |
| Tolerated | Willing to participate despite limited enjoyment |
| Unwelcome | Does not want the interaction |
| Prohibited | Explicitly established boundary |

Boundaries can depend on the individual, relationship, emotional state,
setting, prior agreements, type of interaction and willingness at that moment.
One character's boundaries might look like this:

| Interaction | Stranger | Acquaintance | Close friend |
| --- | --- | --- | --- |
| Personal questions | Unwelcome | Conditional | Welcome |
| Friendly teasing | Unwelcome | Conditional | Desired |
| Borrowing possessions | Prohibited | Unwelcome | Conditional |
| Unexpected visits | Prohibited | Unwelcome | Welcome |
| Discussing insecurities | Unwelcome | Unwelcome | Conditional |

Relationship progression may change receptiveness, but no numerical score
overrides a boundary or substitutes for willingness. Respecting a stated
boundary can itself build Trust and Comfort.

## 6. Character needs

Preferences describe what a character generally likes. Needs describe what
they currently lack. **Higher numbers represent greater unmet need.**

| Need | 0 | 100 |
| --- | --- | --- |
| Hunger | Satisfied | Extremely hungry |
| Rest | Fully rested | Exhausted |
| Socialization | Socially satisfied | Extremely lonely |
| Solitude | Comfortable with company | Desperate for privacy |
| Entertainment | Stimulated | Extremely bored |
| Affection | Emotionally fulfilled | Starved for affection |
| Recognition | Appreciated | Feeling overlooked |
| Security | Safe | Extremely insecure |
| Autonomy | Independent | Feeling controlled |
| Belonging | Accepted | Feeling excluded |
| Achievement | Accomplished | Feeling unsuccessful |
| Novelty | Sufficient variety | Craving something new |
| Understanding | Feeling understood | Feeling misunderstood |
| Emotional Release | Emotionally settled | Overwhelmed by pent-up emotions |
| Purpose | Fulfilled | Feeling directionless |
| Emotional Intimacy | Deeply connected | Craving meaningful connection |
| Competence | Capable | Feeling inadequate |
| Respect | Valued | Feeling dismissed |

Needs accumulate at different rates based on personality, environment, time
and experience. Sociable characters may develop a need for company quickly.
Opposing needs can coexist: someone who is both lonely and socially exhausted
might want a trusted friend's quiet presence rather than a party.

### How needs change the value of a dinner invitation

| Current state | Likely response |
| --- | --- |
| Hungry and lonely | Enthusiastically accepts |
| Hungry but socially exhausted | Prefers a quiet dinner |
| Not hungry but lonely | Appreciates the companionship |
| Full and socially satisfied | Feels neutral |
| Exhausted and craving solitude | Likely declines |
| Recently excluded by others | Appreciates being included |

An ordinary gesture at the right moment can matter more than an extravagant
one at the wrong moment.

## 7. Character feelings

Track simultaneous feelings rather than one happiness meter. Each feeling
runs from 0 to 100. The possible effects below depend on what caused the
emotion and whom the character holds responsible.

### Positive feelings

| Feeling | Primary triggers | Possible influence |
| --- | --- | --- |
| Happiness | Enjoyable experiences | Affection |
| Amusement | Humor and entertaining behavior | Playfulness, Comfort |
| Excitement | Anticipation and stimulation | Attachment, interest in shared activities |
| Contentment | Satisfied needs and peaceful experiences | Comfort |
| Gratitude | Meaningful help | Affection, Trust |
| Admiration | Impressive behavior and achievements | Respect |
| Pride | Recognition and accomplishment | Confidence, positive associations |
| Relief | Resolution of danger or stress | Trust, Comfort |
| Curiosity | Interesting discoveries | Desire for interaction |
| Warmth | Affectionate and caring behavior | Affection, Emotional Intimacy |
| Hope | Positive future expectations | Willingness to reconnect |
| Validation | Feeling understood or appreciated | Trust, Comfort |
| Belonging | Inclusion and acceptance | Attachment |

### Negative feelings

| Feeling | Primary triggers | Possible influence |
| --- | --- | --- |
| Sadness | Loss and disappointment | Withdrawal or support seeking |
| Anger | Perceived wrongdoing | Resentment, reduced Affection |
| Frustration | Blocked goals | Irritation |
| Anxiety | Uncertainty and anticipated threats | Reduced Comfort |
| Fear | Perceived danger | Avoidance, reduced Trust |
| Embarrassment | Unwanted exposure | Reduced Comfort |
| Shame | Negative self-evaluation | Withdrawal |
| Guilt | Causing harm | Attempts to make amends |
| Disappointment | Unmet expectations | Reduced Trust or Respect |
| Jealousy | Threatened connection | Reassurance seeking or conflict |
| Envy | Unfavorable comparison | Competitiveness or resentment |
| Loneliness | Unmet connection needs | Companionship seeking |
| Boredom | Lack of stimulation | Reduced activity interest |
| Disgust | Strong aversion or value violation | Avoidance |
| Rejection | Perceived exclusion | Reduced Comfort, insecurity |

### Mixed or contextual feelings

| Feeling | Description |
| --- | --- |
| Nostalgia | Emotional response to meaningful memories |
| Anticipation | Emotional investment in a future event |
| Longing | Desire for an absent person or experience |
| Surprise | Response to unexpected events |
| Sympathy | Emotional response to another's suffering |
| Confusion | Difficulty interpreting events or intentions |
| Vulnerability | Feeling emotionally exposed |
| Determination | Motivation to overcome an obstacle |
| Suspicion | Uncertainty about another's motives |
| Awe | Being overwhelmed by something impressive |

### Emotional intensity

| Score | Intensity |
| --- | --- |
| 0 | Absent |
| 1 to 15 | Faint |
| 16 to 30 | Mild |
| 31 to 50 | Noticeable |
| 51 to 70 | Strong |
| 71 to 85 | Intense |
| 86 to 100 | Overwhelming |

For example, a character might feel Warmth 81, Happiness 72, Gratitude 63,
Embarrassment 48, Curiosity 42, Amusement 35 and Anxiety 26. They are enjoying
themselves and feel deeply appreciative, but also embarrassed and nervous.

## 8. Sources and targets of feelings

Separate general feelings from those directed toward a person, tied to a
situation or directed toward oneself. Emma might experience all of these
at once:

| Source or target | Feeling or state | Intensity |
| --- | --- | ---: |
| General | Tiredness | 75 |
| General | Loneliness | 45 |
| James | Gratitude | 65 |
| James | Warmth | 55 |
| James | Embarrassment | 35 |
| Sarah | Anger | 70 |
| Sarah | Disappointment | 60 |
| Herself | Guilt | 30 |
| Upcoming presentation | Anxiety | 85 |

Emma may be less patient with James because she is tired or angry with Sarah.
That does not mean James caused her anger. Distinguish emotional spillover
into behavior from responsibility for the event when awarding relationship
points.

## 9. Relationship expectations

Expectations are directional scores from 0 to 100. They develop from
personality, preferences, shared history, promises and established routines.

| Expectation | What one person expects of another |
| --- | --- |
| Attention | Initiating contact and spending time together |
| Reliability | Fulfilling commitments |
| Loyalty | Standing by them |
| Affection | Expressing warmth |
| Reciprocity | Returning effort |
| Availability | Making time when needed |
| Understanding | Recognizing emotional needs |
| Honesty | Disclosing relevant information |
| Support | Helping during difficulties |
| Respect | Acknowledging dignity and boundaries |

Consider the response when someone forgets the character's birthday:

| Person | Expected recognition | Emotional response |
| --- | ---: | --- |
| Stranger | 0 | None |
| Casual acquaintance | 15 | Minimal |
| Close friend | 75 | Disappointment |
| Lifelong best friend | 95 | Hurt and disappointment |

An acquaintance unexpectedly remembering the birthday might have an outsized
positive effect. Deepening relationships can raise expectations and make
disappointment more painful. Expectations do not establish entitlement:
someone may feel disappointed even when the other person did nothing wrong.

## 10. Interaction evaluation and point calculation

Describe the interaction before judging it. The following example follows a
birthday gift through five stages. The point changes illustrate possible
balancing, not a fixed conversion table.

```json
{
  "interaction": "Give Handmade Birthday Gift",
  "tags": [
    "gift",
    "handmade",
    "sentimental",
    "birthday",
    "personal_attention"
  ],
  "effort": 85,
  "personalization": 90,
  "publicity": 10,
  "surprise": 75,
  "social_intensity": 25
}
```

### Step 1: Evaluate preference compatibility

For each relevant, known preference, normalize importance and relevance to
0 through 1. Keep the preference score on its signed scale.

```text
Weight = Importance factor * Interaction relevance
Preference impact = Preference score * Weight
Compatibility = Sum of preference impacts / Sum of weights
```

| Preference | Score | Importance | Relevance |
| --- | ---: | ---: | ---: |
| Receiving gifts | +60 | 70 | 100% |
| Handmade objects | +95 | 90 | 100% |
| Sentimental gestures | +85 | 80 | 100% |
| Surprises | -30 | 40 | 75% |
| Personal attention | +80 | 90 | 100% |

Here the weighted score is approximately +72. The recipient's mild dislike
of surprises does not outweigh their appreciation of the handmade gift. If
there is no weight to average, there is no preference evidence. Evaluate
strong aversions and boundary violations separately so unrelated positives
cannot average them away.

### Step 2: Determine need satisfaction

| Unmet need | Before | After | Satisfaction |
| --- | ---: | ---: | ---: |
| Recognition | 80 | 30 | 50 |
| Affection | 65 | 40 | 25 |
| Belonging | 55 | 35 | 20 |
| Entertainment | 30 | 25 | 5 |

Recognition matters particularly here because the recipient has recently
felt overlooked.

### Step 3: Evaluate context

| Modifier | Example question |
| --- | --- |
| Existing relationship | How comfortable is the recipient accepting a gift from this person? |
| Perceived intention | Does the gesture seem kind or manipulative? |
| Effort | Did the giver invest time and thought? |
| Timing | Was the gesture welcome or an interruption? |
| Environment | Was the exchange private or public? |
| Current feelings | Was the recipient lonely or overwhelmed? |
| Expectations | Was this unexpected kindness or a routine obligation? |
| Repetition | Has the giver repeated the same gesture many times? |
| Memories | Does the gift connect to a meaningful past event? |
| Personalization | Does it show the giver knows the recipient? |

### Step 4: Generate emotional responses

```text
Happiness        +25
Gratitude        +38
Warmth           +32
Validation       +40
Surprise         +18
Embarrassment     +5
```

### Step 5: Translate feelings into relationship changes

Attribute each reaction to its source. These are candidate effects, not
automatic rewards for every active feeling.

| Response | Possible relationship effect |
| --- | --- |
| Happiness | Affection increases |
| Gratitude | Affection increases; demonstrated reliability can also increase Trust |
| Warmth | Affection increases; repeated warmth can build Attachment |
| Validation | Comfort increases |
| Admiration | Respect increases |
| Amusement | Playfulness increases |
| Relief provided by another | Trust increases |
| Vulnerability met with acceptance | Emotional Intimacy increases |
| Humiliation | Comfort decreases; Resentment increases |
| Anger at perceived wrongdoing | Affection decreases; Resentment increases |
| Disappointment over unreliability | Trust decreases |
| Repeated frustration | Irritation increases |

An illustrative result for the handmade gift:

```text
Affection             +6
Trust                 +2
Comfort               +3
Attachment            +2
Emotional Intimacy    +2
```

These adjustments are the result of [scoring the interaction](Relationship_system_design.md#6-scoring-interactions).
Do not also award a second set of generic gift points for the same experience.
The recipient might form a memory:

> James remembered that I loved the little wooden figures my grandfather used
> to make and spent a week making one for my birthday.

## 11. Emotional decay and relationship persistence

Feelings usually fade faster than relationships change. Give each feeling a
base half-life in game time, modified by personality and event significance.

| Feeling | Example base half-life |
| --- | --- |
| Surprise | 5 minutes |
| Amusement | 15 minutes |
| Embarrassment | 30 minutes |
| Excitement | 1 hour |
| Irritation | 1 hour |
| Happiness | 2 hours |
| Gratitude | 6 hours |
| Anxiety | 6 hours |
| Anger | 8 hours |
| Disappointment | 12 hours |
| Sadness | 18 hours |
| Guilt | 24 hours |
| Shame | 36 hours |

```text
Remaining intensity = Initial intensity * 0.5^(Elapsed time / Half-life)
```

Without new triggers, anger starting at 80 with an eight-hour half-life
falls to 40 after eight hours, 20 after sixteen, 10 after twenty-four and
5 after thirty-two.

| Temporary feeling | Possible persistent consequence |
| --- | --- |
| Anger | Resentment |
| Anxiety around someone | Reduced Comfort |
| Admiration | Respect |
| Happiness in someone's company | Affection |
| Feeling safe with someone | Trust |
| Missing someone | Attachment |
| Embarrassment | Reduced Comfort |
| Gratitude | Positive association or indebtedness |

A character can stop feeling angry about a betrayal and still distrust the
person responsible. Apply relationship changes when meaningful events occur,
not every game tick while the emotion remains active.

## 12. Character-specific preference development

A character may dislike an activity in general but enjoy it with a particular
person. These are example effective scores for Emma:

| Preference | General | With James | With Sarah |
| --- | ---: | ---: | ---: |
| Hiking | -30 | +45 | -40 |
| Dancing | -60 | +20 | -70 |
| Teasing | -20 | +75 | -55 |
| Intellectual debate | +80 | +90 | +25 |
| Quiet companionship | +60 | +85 | +10 |
| Spontaneous trips | -45 | +35 | -50 |

Emma enjoys hiking with James because they have meaningful conversations
and he respects her limits. Store a general preference plus a learned
association with the individual.

```text
Effective preference = General preference
                     + Character-specific association
                     + Contextual modifier
                     - Satiation penalty
```

Limit the result to -100 through +100. Repeated positive experiences can
strengthen associations; negative experiences can weaken them. This supports
shared hobbies, favorite locations, inside jokes, traditions, nicknames and
forms of affection unique to the pair. Learned associations do not override
boundaries.

## 13. Preference discovery and character knowledge

Track what each character believes about someone else's preferences
separately from the actual preferences.

| Preference | Emma's actual preference | James's belief | Confidence |
| --- | ---: | ---: | ---: |
| Chocolate | +90 | +85 | 95 |
| Flowers | -20 | +60 | 30 |
| Hiking | -30 | -20 | 65 |
| Surprises | -60 | +40 | 20 |
| Handmade gifts | +95 | +90 | 90 |
| Public compliments | -75 | Unknown | 0 |

Characters learn by asking questions, observing behavior, giving gifts,
sharing activities, hearing from mutual friends, recalling past interactions
and receiving explicit feedback.

Relationship Familiarity describes the breadth and depth of knowledge, not a
guarantee of accuracy. James may think Emma loves flowers because she politely
accepted them several times. His decisions reflect his belief; her reaction
reflects her actual preferences.

## 14. Interpersonal compatibility

Estimate compatibility in several dimensions rather than using a single
hidden score to decide whether two people can become friends.

| Dimension | What it measures |
| --- | --- |
| Activity | Shared enjoyment of activities |
| Conversation | Preferred topics and communication styles |
| Humor | Shared appreciation of humor |
| Emotional | Ability to understand and satisfy emotional needs |
| Values | Alignment of important principles |
| Lifestyle | Schedules, habits and environmental preferences |
| Social | Desired interaction frequency and group size |
| Affection | Alignment between giving and receiving styles |
| Conflict | Ability to navigate disagreements |
| Romantic | Alignment of mutual romantic interests and expectations |
| Complementarity | How well different strengths and tendencies work together |

| Dimension | Emma and James | Emma and Sarah |
| --- | ---: | ---: |
| Activities | 85 | 40 |
| Conversation | 65 | 95 |
| Humor | 90 | 45 |
| Emotional | 75 | 85 |
| Values | 80 | 90 |
| Lifestyle | 60 | 70 |
| Social | 85 | 50 |
| Affection | 70 | 80 |
| Conflict | 50 | 90 |

Emma might seek out James for exciting activities and Sarah for meaningful
conversations and support. Neither relationship is superior. Compatibility
influences the likelihood of positive experiences without determining their
outcome. Understanding, adaptation and shared history can change the picture.

## 15. Autonomous character decisions

Score available actions using the character's knowledge and beliefs, not
another character's hidden scores.

```text
Action desirability = Expected enjoyment
                    + Expected need satisfaction
                    + Relationship motivation
                    + Goal progress
                    + Emotional impulse
                    + Expected benefit to others
                    - Effort cost
                    - Perceived risk
                    - Expected discomfort
```

### Emma's evening plans

Emma's unmet needs are Socialization 80, Entertainment 65, Rest 55, Affection
70 and Solitude 20. This example combines costs and omits terms that are equal
across choices. Totals rank actions; they are not relationship scores.

| Activity | Enjoyment | Need satisfaction | Relationship motivation | Cost | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Watch television alone | 40 | 25 | 0 | 5 | 60 |
| Call Sarah | 55 | 65 | 40 | 10 | 150 |
| Go hiking alone | 20 | 15 | 0 | 50 | -15 |
| Invite James over | 75 | 85 | 65 | 15 | 210 |
| Attend a large party | 35 | 50 | 15 | 60 | 40 |

Emma is most motivated to invite James over. James decides independently
whether to accept. If he declines, his explanation, their relationship,
her expectations and her current feelings influence whether she responds
with understanding, disappointment, insecurity or irritation.

## 16. Worked example: three surprise parties

Alex organizes the same surprise birthday party for three different people.
The tables compare each recipient's experience and their resulting relationship
changes toward Alex.

| Starting condition | Olivia | Nathan | Rachel |
| --- | ---: | ---: | ---: |
| Sociability | +90 | -80 | +20 |
| Enjoys surprises | +95 | -90 | -60 |
| Enjoys public attention | +85 | -85 | -50 |
| Trust in Alex | 70 | 70 | 85 |

### Olivia: a welcome celebration

Olivia loves parties (+90). She has been lonely (75) and feels overlooked
(unmet Recognition 80). The party makes her feel included and appreciated.

| Emotional changes | Relationship changes |
| --- | --- |
| Happiness +60, Excitement +70, Gratitude +55, Validation +65, Belonging +50 | Affection +12, Trust +4, Comfort +6, Attachment +5, Playfulness +3 |

Olivia considers it one of the most thoughtful things anyone has done for her.

### Nathan: a kind thought, an uncomfortable evening

Nathan dislikes parties (-75), needs solitude (85) and would still like some
recognition (60). He appreciates the thought but hates the experience.

| Emotional changes | Relationship changes |
| --- | --- |
| Anxiety +65, Embarrassment +70, Irritation +35, Gratitude +30, Validation +20 | Affection +1, Comfort -8, Irritation +6, Trust -2 |

Nathan wishes Alex understood him better. His gratitude and discomfort coexist.

### Rachel: a disregarded boundary

Rachel values autonomy (95), feels controlled (unmet Autonomy 80) and explicitly
asked Alex not to organize a surprise party.

| Emotional changes | Relationship changes |
| --- | --- |
| Anger +75, Disappointment +80, Embarrassment +45, Frustration +70, Gratitude +10 | Affection -6, Trust -15, Respect -8, Comfort -10, Resentment +18 |

Rachel forms a memory:

> I specifically asked Alex not to organize a surprise party. Alex knew how I
> felt and did it anyway.

Rachel dislikes surprises less than Nathan does, yet the damage to her trust
is greater. Alex disregarded a boundary she had already communicated.

## 17. Recommended starting system

Start with a smaller set of scores and extend it as activities require more
detail. The full examples above illustrate both initial and optional scales.

| System | Starting scale count | Scope |
| --- | ---: | --- |
| Personality | 12 | Per character |
| Needs | 12 | Per character |
| Feelings | 20 | Per character, with optional sources and targets |
| Preferences | Extensible | Per character |
| Relationships | 16 | Per directed character pairing |
| Expectations | Dynamic | Per directed character pairing |
| Preference knowledge | Dynamic | Per directed character pairing |
| Memories | Dynamic | Per character or shared event |

### Core personality and needs

| # | Personality | Needs |
| ---: | --- | --- |
| 1 | Sociability | Rest |
| 2 | Emotional Sensitivity | Socialization |
| 3 | Emotional Stability | Solitude |
| 4 | Empathy | Entertainment |
| 5 | Openness | Affection |
| 6 | Confidence | Recognition |
| 7 | Independence | Security |
| 8 | Assertiveness | Autonomy |
| 9 | Agreeableness | Belonging |
| 10 | Patience | Achievement |
| 11 | Forgiveness | Understanding |
| 12 | Impulsiveness | Emotional Intimacy |

### Core feelings

| Positive | Negative | Mixed |
| --- | --- | --- |
| Happiness | Sadness | Curiosity |
| Amusement | Anger | Surprise |
| Excitement | Frustration | Anticipation |
| Contentment | Anxiety | Vulnerability |
| Gratitude | Embarrassment | |
| Admiration | Disappointment | |
| Warmth | Guilt | |
| Validation | Jealousy | |

### Preference records and relationship scores

Each preference record contains an identifier, category, score, importance,
flexibility, familiarity, privacy, satiation, character-specific associations
and relevant conditions.

Retain the [16 starting relationship scales](Relationship_system_design.md#10-recommended-starting-system).
Keep similarly named scores distinct. For example, unmet Affection describes
how much care Emma currently wants, while Affection toward James describes how
much she likes him.

## 18. Character Studio integration

One possible character editor layout:

```text
Character editor
|-- Identity
|-- Appearance
|-- Background
|-- Personality
|   |-- Personality scales
|   |-- Behavioral tendencies
|   `-- Emotional characteristics
|-- Preferences
|   |-- Material preferences
|   |-- Activities
|   |-- Social interactions
|   |-- Interpersonal traits
|   |-- Affection preferences
|   |-- Values and principles
|   `-- Personal boundaries
|-- Needs
|   |-- Baseline needs
|   |-- Accumulation rates
|   `-- Satisfaction rates
|-- Feelings
|   |-- Emotional baseline
|   |-- Emotional sensitivity
|   |-- Recovery rates
|   `-- Emotional triggers
|-- Relationships
|   |-- Relationship parameters
|   |-- Relationship dynamics
|   |-- Expectations
|   |-- Known preferences
|   |-- Character-specific associations
|   `-- Relationship memories
|-- Goals and motivations
`-- Current state
```

Separate the authored definition from the state of each simulation so the
same character can participate in independent stories without permanently
changing the original definition.

| Authored character definition | Runtime character state |
| --- | --- |
| Baseline personality | Current emotional state |
| Starting preferences | Learned preferences |
| Core values | Current unmet needs |
| Personal boundaries | Active relationship scores |
| Emotional sensitivity | Recent interaction history |
| Need accumulation rates | Acquired memories |
| Initial relationships | Discovered preferences |
| Starting motivations | Current intentions |

## 19. Using an LLM as the interaction judge

Character Studio could use a language model to interpret dialogue and
narrate reactions while the game engine maintains authoritative scores.

### Interpret the interaction

> James: "I know you've had a terrible week. I canceled my plans tonight,
> picked up your favorite food, and thought we could just sit together and
> watch something. You don't have to talk about anything unless you want to."

The model could describe what it observed:

```json
{
  "actor": "James",
  "recipient": "Emma",
  "interaction_types": [
    "emotional_support",
    "thoughtful_gesture",
    "quality_time",
    "acts_of_service"
  ],
  "observed_attributes": {
    "effort": 75,
    "personalization": 90,
    "consideration": 95,
    "respect_for_autonomy": 95,
    "social_pressure": 5
  },
  "potential_needs_addressed": [
    "affection",
    "understanding",
    "security",
    "socialization"
  ],
  "potential_preference_tags": [
    "favorite_food",
    "quiet_companionship",
    "emotional_support"
  ]
}
```

### Calculate consequences

Given the same interpretation and starting state, the game engine should
produce the same result:

1. Retrieve Emma's actual preferences.
2. Retrieve her current feelings and unmet needs.
3. Retrieve her relationship with James.
4. Check boundaries, expectations and relevant memories.
5. Calculate emotional responses.
6. Apply relationship point changes.
7. Decide whether to create a lasting memory.
8. Update [available activities](Relationship_system_design.md#5-unlocking-relationship-activities) and future behavior probabilities.

### Express the resulting experience

Give the model a concise account of the updated state so it can express
Emma's reaction in character:

> Emma looked down at the familiar takeout container, then back at James.
> "You remembered." She smiled, visibly relaxing for the first time that
> evening. "Actually, sitting here and doing absolutely nothing sounds perfect."

This division preserves natural dialogue while making progression easier to
explain, reproduce and balance. The model does not have to remember every
past interaction or decide how many points to award.

## 20. Design philosophy

The best way to build a relationship with one character should not necessarily
work with another. Reward listening, remembering, reliability, thoughtful
timing, emotional awareness, respect for boundaries and meaningful shared
experiences. Leave room for misunderstandings, conflicting preferences,
mistakes, reconciliation and growth.

Every character should be able to answer six questions consistently as their
story changes:

| Question | Responsible system |
| --- | --- |
| Who am I? | Personality and values |
| What do I like? | Preferences |
| What do I need right now? | Needs |
| How do I feel right now? | Feelings |
| How do I feel about you? | Relationships |
| Why do I feel that way about you? | Memories |
