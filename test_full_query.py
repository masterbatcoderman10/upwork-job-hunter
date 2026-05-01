#!/usr/bin/env python3
"""Test full query with both aliases — exact query the user sent."""
import asyncio
import json
import logging
import sqlite3
import shutil
import tempfile
from pathlib import Path

from camoufox import AsyncCamoufox

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger(__name__)

FIREFOX_PROFILE = Path("/Users/mali/Library/Application Support/Firefox/Profiles/6rd2ksu0.default-release")
COOKIES_SQLITE = FIREFOX_PROFILE / "cookies.sqlite"
GRAPHQL_ENDPOINT = "https://www.upwork.com/api/graphql/v1"

QUERY = """fragment JobPubOpeningInfoFragment on Job {
    ciphertext
    id
    type
    access
    title
    hideBudget
    createdOn
    notSureProjectDuration
    notSureFreelancersToHire
    notSureExperienceLevel
    notSureLocationPreference
    premium
}
fragment JobPubOpeningSegmentationDataFragment on JobSegmentation {
    customValue
    label
    name
    sortOrder
    type
    value
    skill {
        description
        externalLink
        prettyName
        skill
        id
    }
}
fragment JobPubOpeningSandDataFragment on SandsData {
    occupation {
        freeText
        ontologyId
        prefLabel
        id
        uid: id
    }
    ontologySkills {
        groupId
        id
        freeText
        prefLabel
        groupPrefLabel
        relevance
    }
    additionalSkills {
        groupId
        id
        freeText
        prefLabel
        relevance
    }
}
fragment JobPubOpeningFragment on JobPubOpeningInfo {
    status
    postedOn
    publishTime
    sourcingTime
    startDate
    deliveryDate
    workload
    contractorTier
    description
    info {
        ...JobPubOpeningInfoFragment
    }
    segmentationData {
        ...JobPubOpeningSegmentationDataFragment
    }
    sandsData {
        ...JobPubOpeningSandDataFragment
    }
    category {
        name
        urlSlug
    }
    categoryGroup {
        name
        urlSlug
    }
    budget {
        amount
        currencyCode
    }
    annotations {
        customFields
        tags
    }
    engagementDuration {
        label
        weeks
    }
    extendedBudgetInfo {
        hourlyBudgetMin
        hourlyBudgetMax
        hourlyBudgetType
    }
    attachments @include(if: $isLoggedIn) {
        fileName
        length
        uri
    }
    clientActivity {
        lastBuyerActivity
        totalApplicants
        totalHired
        totalInvitedToInterview
        unansweredInvites
        invitationsSent
        numberOfPositionsToHire
    }
    deliverables
    deadline
    tools {
        name
    }
}
fragment JobQualificationsFragment on JobQualifications {
    countries
    earnings
    groupRecno
    languages
    localDescription
    localFlexibilityDescription
    localMarket
    minJobSuccessScore
    minOdeskHours
    onSiteType
    prefEnglishSkill
    regions
    risingTalent
    shouldHavePortfolio
    states
    tests
    timezones
    type
    locationCheckRequired
    group {
        groupId
        groupLogo
        groupName
    }
    location {
        city
        country
        countryTimezone
        offsetFromUtcMillis
        state
        worldRegion
    }
    locations {
        id
        type
    }
    minHoursWeek @skip(if: $isLoggedIn)
}
fragment JobAuthDetailsOpeningFragment on JobAuthOpeningInfo {
    job {
        ...JobPubOpeningFragment
    }
    qualifications {
        ...JobQualificationsFragment
    }
    questions {
        question
        position
    }
}
fragment JobPubBuyerInfoFragment on JobPubBuyerInfo {
    location {
        offsetFromUtcMillis
        countryTimezone
        city
        country
    }
    stats {
        totalAssignments
        activeAssignmentsCount
        hoursCount
        feedbackCount
        score
        totalJobsWithHires
        totalCharges {
            amount
        }
    }
    company {
        name @include(if: $isLoggedIn)
        companyId @include(if: $isLoggedIn)
        isEDCReplicated
        contractDate
        profile {
            industry
            size
        }
    }
    jobs {
        openCount
        postedCount @include(if: $isLoggedIn)
        openJobs {
            id
            uid: id
            isPtcPrivate
            ciphertext
            title
            type
        }
    }
    avgHourlyJobsRate @include(if: $isLoggedIn) {
        amount
    }
}
fragment JobAuthDetailsBuyerWorkHistoryFragment on BuyerWorkHistoryItem {
    isPtcJob
    status
    isEDCReplicated
    isPtcPrivate
    startDate
    endDate
    totalCharge
    totalHours
    jobInfo {
        title
        id
        uid: id
        access
        type
        ciphertext
    }
    contractorInfo {
        contractorName
        accessType
        ciphertext
    }
    rate {
        amount
    }
    feedback {
        feedbackSuppressed
        score
        comment
    }
    feedbackToClient {
        feedbackSuppressed
        score
        comment
    }
}
fragment JobAuthDetailsBuyerFragment on JobAuthBuyerInfo {
    enterprise
    isPaymentMethodVerified
    info {
        ...JobPubBuyerInfoFragment
    }
    workHistory {
        ...JobAuthDetailsBuyerWorkHistoryFragment
    }
}
fragment JobAuthDetailsCurrentUserInfoFragment on JobCurrentUserInfo {
    owner
    freelancerInfo {
        profileState
        applied
        devProfileCiphertext
        hired
        application {
            vjApplicationId
        }
        pendingInvite {
            inviteId
        }
        contract {
            contractId
            status
        }
        hourlyRate {
            amount
        }
        qualificationsMatches {
            matches {
                clientPreferred
                clientPreferredLabel
                freelancerValue
                freelancerValueLabel
                qualification
                qualified
            }
        }
    }
}
query JobAuthDetailsQuery(
    $id: ID!
    $isFreelancerOrAgency: Boolean!
    $isLoggedIn: Boolean!
) {
    jobAuthDetails(id: $id) {
        hiredApplicantNames
        topClient
        opening {
            ...JobAuthDetailsOpeningFragment
        }
        buyer {
            ...JobAuthDetailsBuyerFragment
        }
        currentUserInfo {
            ...JobAuthDetailsCurrentUserInfoFragment
        }
        similarJobs {
            id
            uid: id
            ciphertext
            title
            snippet
        }
        workLocation {
            onSiteCity
            onSiteCountry
            onSiteReason
            onSiteReasonFlexible
            onSiteState
            onSiteType
        }
        phoneVerificationStatus {
            status
        }
        applicantsBidsStats {
            avgRateBid {
                amount
                currencyCode
            }
            minRateBid {
                amount
                currencyCode
            }
            maxRateBid {
                amount
                currencyCode
            }
        }
        specializedProfileOccupationId @include(if: $isFreelancerOrAgency)
        applicationContext @include(if: $isFreelancerOrAgency) {
            freelancerAllowed
            clientAllowed
        }
    }
}"""

VARIABLES = {
    "id": "~022047961680505338458",
    "isFreelancerOrAgency": True,
    "isLoggedIn": True,
}


def extract_cookies(cookies_sqlite: Path):
    tmp = Path(tempfile.mkdtemp()) / "cookies.sqlite"
    shutil.copy2(cookies_sqlite, tmp)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT name, value, host, path, isSecure FROM moz_cookies "
            "WHERE host LIKE '%upwork%'"
        ).fetchall()
    finally:
        conn.close()
    return [{"name": r["name"], "value": r["value"], "domain": r["host"],
             "path": r["path"] or "/", "secure": bool(r["isSecure"])} for r in rows]


def extract_candidates(cookies_sqlite: Path):
    tmp = Path(tempfile.mkdtemp()) / "cookies.sqlite"
    shutil.copy2(cookies_sqlite, tmp)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT name, value FROM moz_cookies "
            "WHERE host LIKE '%upwork%' AND LENGTH(value) > 20"
        ).fetchall()
    finally:
        conn.close()
    OAUTH_HINTS = ("token", "visitor", "auth", "sb", "asb", "vt")
    return {r["name"]: r["value"] for r in rows
            if any(h in r["name"].lower() for h in OAUTH_HINTS)}


async def gql_fetch(page, token: str, query: str,
                    variables: dict | None = None,
                    operation_name: str | None = None,
                    alias: str | None = None):
    url = GRAPHQL_ENDPOINT + (f"?alias={alias}" if alias else "")
    payload = {"token": token, "url": url, "query": query,
               "variables": variables or {}, "operation_name": operation_name}
    await page.evaluate("(d) => { window.__gql = d; }", payload)
    result = await page.evaluate(
        """async () => {
            const d = window.__gql;
            const body = { query: d.query, variables: d.variables };
            if (d.operation_name) body.operationName = d.operation_name;
            const r = await fetch(d.url, {
                method: "POST",
                headers: { "Authorization": "Bearer " + d.token, "Content-Type": "application/json" },
                body: JSON.stringify(body)
            });
            let json;
            try { json = await r.json(); } catch (e) { return { __http_status: r.status, __parse_error: String(e) }; }
            json.__http_status = r.status;
            return json;
        }"""
    )
    return result


async def verify_auth(page, token: str):
    AUTH_QUERY = "query { user { id rid nid } requestMetadata { sudo } }"
    resp = await gql_fetch(page, token, AUTH_QUERY, alias="user-context")
    if resp.get("errors"):
        return False
    user = (resp.get("data") or {}).get("user") or {}
    return bool(user.get("id"))


async def verify_feed(page, token: str):
    FEED_QUERY = "query MostRecentJobsFeedQuery($limit: Int) { mostRecentJobsFeed(limit: $limit) { results { id } paging { total } } }"
    resp = await gql_fetch(page, token, FEED_QUERY,
                          variables={"limit": 1},
                          operation_name="MostRecentJobsFeedQuery",
                          alias="mostRecentJobsFeedQuery")
    if resp.get("errors"):
        return False
    feed = resp.get("data", {}).get("mostRecentJobsFeed", {})
    return bool(feed.get("paging", {}).get("total") or feed.get("results"))


async def get_working_token(page, cookies_sqlite: Path):
    candidates = extract_candidates(cookies_sqlite)
    for name, value in candidates.items():
        log.info("Trying '%s': %s...", name, value[:20])
        if await verify_auth(page, value) and await verify_feed(page, value):
            log.info("Found working token '%s'", name)
            return value
    return None


async def main():
    cookies = extract_cookies(COOKIES_SQLITE)
    log.info("Extracted %d cookies", len(cookies))

    async with AsyncCamoufox(headless=True) as browser:
        ctx = await browser.new_context()
        if cookies:
            await ctx.add_cookies(cookies)
        page = await ctx.new_page()

        await page.goto("https://www.upwork.com", wait_until="networkidle", timeout=30000)
        log.info("Page URL: %s", page.url)

        token = await get_working_token(page, COOKIES_SQLITE)
        if not token:
            log.error("No working token")
            return
        log.info("Token: %s...", token[:30])

        for alias in ["gql-query-jobauthdetails", "gql-query-get-auth-job-details"]:
            log.info("\n=== alias=%s ===", alias)
            resp = await gql_fetch(page, token, QUERY,
                                  variables=VARIABLES,
                                  operation_name="JobAuthDetailsQuery",
                                  alias=alias)
            log.info("HTTP status: %s", resp.get("__http_status"))
            if resp.get("errors"):
                log.info("GraphQL errors: %s", resp["errors"])
            elif "data" in resp and resp["data"]:
                d = resp["data"].get("jobAuthDetails")
                if d:
                    job = d.get("opening", {}).get("job", {})
                    buyer = d.get("buyer", {})
                    s = json.dumps(resp["data"])
                    log.info("SUCCESS! Response size: %d bytes", len(s))
                    log.info("  title: %s", job.get("info", {}).get("title"))
                    log.info("  contractorTier: %s", job.get("contractorTier"))
                    log.info("  budget: %s", job.get("budget"))
                    log.info("  clientActivity: %s", job.get("clientActivity"))
                    log.info("  buyer.enterprise: %s", buyer.get("enterprise"))
                    log.info("  buyer.info.stats: %s", buyer.get("info", {}).get("stats"))
                    log.info("  currentUserInfo.owner: %s", d.get("currentUserInfo", {}).get("owner"))
                    log.info("  applicantsBidsStats: %s", d.get("applicantsBidsStats"))
                    # Save full response
                    fname = f"/Users/mali/Documents/Projects/tools/upwork-job-hunter/output/full_response_{alias}.json"
                    with open(fname, "w") as f:
                        json.dump(resp["data"], f, indent=2)
                    log.info("  Full response saved to: %s", fname)
                else:
                    log.info("jobAuthDetails null")
            else:
                log.info("No data: %s", {k: v for k, v in resp.items() if k != "__http_status"})


if __name__ == "__main__":
    asyncio.run(main())
