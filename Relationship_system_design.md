# Relationship System Design

**Relationship progression determines what characters are willing to do together.
Relationship dynamics determine how they do it.**

Two characters can love each other without trusting each other, respect each
other without liking each other, or enjoy spending time together without forming
a deep emotional connection. A single friendship meter cannot tell those stories.

This game design proposal groups relationship scores into four categories:

- **Bond:** How deeply connected are the characters?
- **Dynamics:** How do they behave around each other?
- **Attraction and intimacy:** What kinds of closeness do they want or share?
- **Conflict:** What complicates the relationship?

The full design describes 26 possible scales. The [recommended starting system](#10-recommended-starting-system)
uses 16. Point values and unlock thresholds are examples for playtesting, not
fixed balance rules or a description of implemented features.

## 1. Bond parameters

Bond scores determine how close characters become and which activities they
consider. For the first five scales, zero is neutral. Familiarity measures
accumulated knowledge, so it starts at zero and cannot go negative.

| Parameter | Low end | High end | Question |
| --- | --- | --- | --- |
| Affection | -100: Dislike | +100: Adoration | How much do I like you? |
| Trust | -100: Distrust | +100: Complete faith | How safe is it to put my interests in your hands? |
| Respect | -100: Contempt | +100: Admiration | How highly do I regard your abilities, values and judgment? |
| Comfort | -100: Unease | +100: Completely at ease | How much can I be myself around you? |
| Attachment | -100: Aversion to closeness | +100: Deep attachment | How much do I want you to stay in my life? |
| Familiarity | 0: Stranger | 100: Knows them intimately | How well do I know you? |

### Affection

Kindness, thoughtful gifts, enjoyable experiences and emotional support raise
affection. Insults, cruelty, selfishness and disappointment lower it. Higher
affection encourages warm dialogue, voluntary companionship, gifts and favors.
A character might adore someone they consider completely irresponsible.

### Trust

Keeping promises, protecting secrets and being honest build trust. Betrayal,
manipulation, broken promises and abandonment erode it. Trust should generally
be slower to build than to lose. It makes characters willing to confide in each
other, lend valuables and share responsibilities.

### Respect

Competence, integrity, courage and conviction can earn respect. Hypocrisy,
incompetence or behavior that violates the observer's values can cost it.
Characters seek advice, accept leadership and pursue mentorship or professional
collaboration with people they respect. Even sworn enemies can admire each other.

### Comfort

Acceptance, shared downtime and kind responses to vulnerability build comfort.
Embarrassment, criticism, humiliation and unpredictable behavior undermine it.
Comfort allows casual visits, private jokes, unguarded conversation and activities
that would otherwise feel awkward. A character can deeply respect someone and
still feel uneasy in their company.

### Attachment

Shared milestones, routines, emotional reliance and overcoming adversity together
build attachment. Prolonged separation, emotional distance and growing independence
can weaken it. Attachment influences how much characters miss each other, how
they react to reunions and whether they prioritize each other's needs or make
long-term plans. Someone can remain attached to a person they no longer like.

### Familiarity

Observation, conversation and shared experiences reveal habits, history and
preferences. Familiarity rarely decreases. It unlocks personalized gifts,
knowledge-based dialogue, anticipating needs, recognizing lies and recalling
shared memories. A lifelong enemy may know someone better than their newest friend.

## 2. Relationship dynamics

Neither end of a behavioral scale is inherently better. A serious character
might become a goofball around a childhood friend while remaining formal with
a beloved mentor. Score the behavior within each relationship, not just the
character's general personality.

| Parameter | -100 | 0 | +100 |
| --- | --- | --- | --- |
| Playfulness | Serious | Situational | Silly |
| Formality | Casual | Neutral | Formal |
| Assertiveness | Yielding | Balanced | Dominant |
| Competitiveness | Cooperative | Neutral | Competitive |
| Directness | Tactful | Balanced | Blunt |
| Expressiveness | Reserved | Moderate | Openly expressive |
| Protectiveness | Hands-off | Balanced | Protective |
| Adventurousness | Routine-oriented | Flexible | Spontaneous |

### Playfulness

Serious companions favor sincere conversations and purposeful activities.
Playful companions trade nicknames, tease each other, invent ridiculous
challenges and develop inside jokes.

### Formality

Casual relationships allow informal language, relaxed manners and spontaneous
visits. Formal relationships favor titles, invitations and established etiquette.
High affection and high formality can coexist: two close friends might take
great pleasure in sending each other elaborate invitations.

### Assertiveness

Assertive characters propose plans and take the lead. Yielding characters
accommodate the other's preferences. Two assertive characters may negotiate or
clash, two yielding characters may struggle to decide, and a mixed pair may
naturally settle into a leader-follower pattern.

### Competitiveness

Cooperative companions share resources and pursue common goals. Competitive
companions turn activities into contests, make wagers and try to outdo each
other. High affection can make them friendly rivals.

### Directness

Tactful characters soften criticism and avoid unnecessary confrontation. Blunt
characters speak plainly and challenge decisions. The same blunt advice may
feel refreshing from a trusted friend and hostile from a distrusted colleague.

### Expressiveness

Reserved characters show care through actions and subtle gestures. Expressive
characters favor enthusiastic greetings, compliments and visible reactions.
This separates feeling something from showing it.

### Protectiveness

Hands-off characters give others room to solve their own problems. Protective
characters check in, warn, defend and offer assistance. Frequent intervention
can cause friction with someone who values independence.

### Adventurousness

Routine-oriented companions return to favorite restaurants and keep traditions.
Spontaneous companions seek surprises, explore and take risks. The same person
can have a quiet reading companion and a friend they routinely get into trouble with.

## 3. Attraction and intimacy

Romance is a separate possibility, not the highest level of friendship. Each
scale runs from 0 to 100.

| Parameter | What it measures |
| --- | --- |
| Romantic Interest | Desire to pursue a romantic relationship. |
| Physical Attraction | How physically appealing one character finds another. |
| Emotional Intimacy | Depth of personal feelings and vulnerability shared with another. |
| Romantic Tension | Anticipation, uncertainty and unresolved romantic chemistry. |
| Commitment | Desire to maintain and invest in an established relationship. |

Separate scales allow physical attraction without romantic interest, romantic
interest with little physical attraction, unrequited love, mutual attraction
between rivals, a slow romance between longtime friends or an enduring
commitment during a decline in affection.

**Emotional intimacy also belongs in close friendships and family relationships.**
Romantic activities require compatible preferences, mutual willingness and
respect for boundaries. A score represents potential interest, not consent.

## 4. Conflict and negative emotions

Track conflict independently of affection. Each scale runs from 0 to 100 and
has its own recovery pattern.

| Parameter | What it measures | Natural decay | Active resolution |
| --- | --- | --- | --- |
| Resentment | Accumulated unresolved grievances | Very slow | Meaningful apologies, changed behavior, reconciliation |
| Jealousy | Perceived threat to a valued relationship or social position | Moderate | Reassurance, addressing insecurity |
| Fear | Anticipation of harm or negative consequences | Slow | Consistent demonstrations of safety |
| Irritation | Short-term annoyance and frustration | Fast | Space, humor, small apologies |
| Guilt | Remorse over how one treated another | Slow | Confession, restitution, forgiveness |
| Indebtedness | Sense that a favor or sacrifice must be repaid | Slow | Returning favors |
| Envy | Desire for another's qualities, possessions or achievements | Moderate | Personal achievement, perspective, acceptance |

Consider a character with Affection 90, Trust 35, Resentment 70 and Attachment
95. They still care deeply about someone who hurt them. They want that person
in their life but hesitate to rely on them. A single score might average away
the very conflict that makes their next conversation interesting.

## 5. Unlocking relationship activities

Use combinations of scores rather than one relationship level. Check the
perspective of the character making the decision: the lender's trust matters
when lending a possession, and the speaker's trust matters when revealing a
secret. For mutual requirements, check both directions independently.

| Activity | Example requirements |
| --- | --- |
| Casual hangout | Affection >= 20, Comfort >= 15 |
| Inside jokes | Familiarity >= 30, Playfulness >= 30 |
| Friendly teasing | Comfort >= 40, Playfulness >= 25 |
| Borrow personal belongings | Lender's Trust >= 45 |
| Unannounced visits | Comfort >= 60, Formality <= -30 |
| Ask for personal advice | Trust >= 40, Respect >= 45 |
| Share embarrassing stories | Comfort >= 50, Trust >= 35 |
| Reveal a personal secret | Trust >= 70, Comfort >= 50 |
| Friendly wagers | Competitiveness >= 40, Affection >= 20 |
| Joint adventure | Trust >= 35, Adventurousness >= 40 |
| Mentorship | Respect >= 65, Trust >= 35 |
| Heart-to-heart conversation | Trust >= 60, Emotional Intimacy >= 40 |
| Establish a shared tradition | Attachment >= 50, Familiarity >= 50 |
| Romantic date | Both characters have Romantic Interest >= 40 |
| Long-term commitment | Both characters have Commitment >= 75 and Trust >= 70 |
| Reconciliation conversation | Resentment >= 35, Affection >= 20 |
| Confront a broken promise | Specific unresolved grievance, Resentment >= 25 |

Different relationships should unlock different content. A serious, formal
friendship deserves as much meaningful content as a silly, casual one. A pair
who never trade pranks might instead establish a weekly dinner tradition or
turn to each other for difficult advice.

## 6. Scoring interactions

One interaction can change several scores at once. These examples describe
the affected character's perspective, not an automatic change for both parties.

| Interaction | Example point changes |
| --- | --- |
| Give a thoughtful gift | Affection +5, Comfort +2 |
| Keep an important promise | Trust +8, Respect +3 |
| Successfully make them laugh | Affection +2, Playfulness +4, Comfort +2 |
| Laugh at their embarrassment | Trust -4, Comfort -6, Irritation +5 |
| Defend them publicly | Trust +6, Affection +5, Indebtedness +4 |
| Win a friendly competition | Respect +3, Competitiveness +4 |
| Share a personal insecurity and receive a positive response | Emotional Intimacy +5, Familiarity +4 |
| Break a significant promise | Trust -18, Resentment +12, Affection -4 |
| Offer a sincere apology | Resentment -6, Irritation -8 |
| Spend a quiet evening together | Comfort +3, Attachment +2 |
| Overcome hardship together | Trust +8, Attachment +7, Respect +4 |
| Repeatedly interrupt them | Irritation +4, Respect -2 |
| Remember an important personal detail | Affection +4, Comfort +2 |

### Personality and context

The same harmless prank can produce very different reactions:

| Recipient's personality | Affection | Comfort | Playfulness | Irritation |
| --- | ---: | ---: | ---: | ---: |
| Mischievous | +5 | +4 | +6 | 0 |
| Easygoing | +2 | +2 | +3 | 0 |
| Reserved | 0 | -2 | +1 | +3 |
| Proud | -3 | -4 | -2 | +6 |
| Highly serious | -2 | -3 | -3 | +5 |

Even a mischievous character may enjoy a prank from a trusted friend but resent
it from a stranger. Being alone or in front of an audience can also change the
reaction. Calculate each affected score separately:

```text
Point change = Base interaction value
             * Personality modifier
             * Relationship context modifier
             * Situational modifier
             * Repetition modifier
```

Reduce rewards for repeating the same successful interaction. Giving the same
gift a hundred times should not maximize a relationship.

## 7. Directional relationships

Track how Alice feels about Bob independently of how Bob feels about Alice.

| Parameter | Alice toward Bob | Bob toward Alice |
| --- | ---: | ---: |
| Affection | 85 | 55 |
| Trust | 90 | 40 |
| Respect | 45 | 85 |
| Comfort | 95 | 60 |
| Attachment | 80 | 35 |
| Romantic Interest | 75 | 10 |
| Protectiveness | 65 | 20 |
| Resentment | 0 | 25 |

Alice considers Bob one of the most important people in her life and has
romantic feelings for him. Bob likes Alice and admires her but remains guarded
because of an unresolved grievance. He does not share her romantic interest.
Alice might confide in Bob, while Bob would hesitate to confide in her. A
romantic date does not meet the mutual interest threshold.

Distinguish three kinds of relationship data:

- **Directional:** Feelings, perceptions, desires and individual behavior toward the other character.
- **Shared:** Milestones, traditions, mutual agreements and experiences that happened to the pair.
- **Derived:** Relationship labels, current chemistry, available activities and interaction probabilities.

## 8. Emergent relationship archetypes

Derive labels from the current scores and history rather than permanently
assigning them. Characters can go from strangers to reluctant allies, friendly
rivals and eventually best friends without a predefined sequence.

| Archetype | Defining pattern |
| --- | --- |
| Best friends | High affection, trust, comfort and attachment |
| Partners in crime | High playfulness, adventurousness, trust and comfort |
| Friendly rivals | High affection, respect and competitiveness |
| Bitter rivals | High respect, competitiveness and resentment; low affection |
| Mentor and student | High directional respect and trust; asymmetric assertiveness |
| Childhood friends | Shared childhood, high familiarity, attachment and comfort; low formality |
| Work friends | High respect and cooperation; moderate affection and low attachment |
| Frenemies | Moderate affection, high competitiveness and resentment; low trust |
| Secret admirer | High one-sided romantic interest and admiration; low expressiveness |
| Estranged family | Family ties, high familiarity, attachment and resentment; low comfort |
| Protective older sibling | Sibling relationship, high attachment, protectiveness and assertiveness |
| Comic duo | High playfulness, comfort and expressiveness |
| Quiet companions | High comfort and affection; low expressiveness and playfulness |
| Love-hate relationship | High attraction, affection, irritation and resentment |
| Reluctant allies | Low affection, moderate trust, high respect and cooperation |
| Sworn enemies | Very low affection and trust; high resentment and familiarity |

## 9. Relationship memories

**Numbers describe how a character feels. Memories explain why.**

Keep a lightweight record of significant events alongside the scores. Examples
from one character's perspective:

- Saved my life.
- Betrayed my confidence.
- Attended my wedding.
- Abandoned me when I needed help.
- Remembered my birthday.
- Helped me achieve a lifelong ambition.
- Humiliated me in front of my friends.
- Forgave me for a serious mistake.
- Shared my first major adventure.
- Stood up for me when nobody else would.

Memories can change future scoring, dialogue, decisions and available activities.
For example, betrayal could reduce trust gains until the characters address
that specific event. A gift might still raise affection, but twenty inexpensive
gifts cannot resolve a broken promise.

## 10. Recommended starting system

Start with 16 scales to keep balancing, debugging and player feedback manageable.

| # | Parameter | Category | Range |
| ---: | --- | --- | --- |
| 1 | Affection | Bond | -100 to +100 |
| 2 | Trust | Bond | -100 to +100 |
| 3 | Respect | Bond | -100 to +100 |
| 4 | Comfort | Bond | -100 to +100 |
| 5 | Attachment | Bond | -100 to +100 |
| 6 | Familiarity | Bond | 0 to 100 |
| 7 | Playfulness | Dynamics | -100 to +100 |
| 8 | Formality | Dynamics | -100 to +100 |
| 9 | Assertiveness | Dynamics | -100 to +100 |
| 10 | Competitiveness | Dynamics | -100 to +100 |
| 11 | Expressiveness | Dynamics | -100 to +100 |
| 12 | Protectiveness | Dynamics | -100 to +100 |
| 13 | Romantic Interest | Attraction | 0 to 100 |
| 14 | Emotional Intimacy | Intimacy | 0 to 100 |
| 15 | Resentment | Conflict | 0 to 100 |
| 16 | Irritation | Conflict | 0 to 100 |

Add other scales when gameplay needs them. For example, the joint adventure
and long-term commitment examples use Adventurousness and Commitment, which
are outside this starting set.

### What the player sees

Show a short description generated from the scores and memories instead of
requiring players to interpret 16 numbers. Offer an optional panel for details.

> **Emma & James: Close Friends**
>
> Emma deeply trusts James and feels completely comfortable around him. They
> share a playful, competitive relationship and frequently challenge each other
> to ridiculous contests.
>
> Emma admires James's determination but is still a little resentful about a
> promise he recently broke.
>
> **Relationship traits:** Inside Jokes, Friendly Rivalry, Unfinished Business
