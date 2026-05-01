#!/usr/bin/env python3
"""Standalone test for gql-query-get-auth-job-details alias.

Auth flow (mirrors extension content.js):
  1. Extract cookies from Firefox cookies.sqlite
  2. Launch camoufox, inject cookies, navigate to upwork.com
  3. Read visitor_gql_token from page sessionStorage
  4. POST to ?alias=gql-query-get-auth-job-details with the user's exact query
"""
import asyncio
import sqlite3
import shutil
import tempfile
import sys
from pathlib import Path

from camoufox import AsyncCamoufox

FIREFOX_PROFILE = Path("/Users/mali/Library/Application Support/Firefox/Profiles/6rd2ksu0.default-release")
COOKIES_SQLITE = FIREFOX_PROFILE / "cookies.sqlite"

GRAPHQL_ENDPOINT = "https://www.upwork.com/api/graphql/v1"
ALIAS = "gql-query-get-auth-job-details"

QUERY = """fragment JobPubOpeningInfoFragment on Job {
    ciphertext id type access title hideBudget createdOn
    notSureProjectDuration notSureFreelancersToHire notSureExperienceLevel
    notSureLocationPreference premium
}
fragment JobPubOpeningSegmentationDataFragment on JobSegmentation {
    customValue label name sortOrder type value
    skill { description externalLink prettyName skill id }
}
fragment JobPubOpeningSandDataFragment on SandsData {
    occupation { freeText ontologyId prefLabel id uid: id }
    ontologySkills { groupId id freeText prefLabel groupPrefLabel relevance }
    additionalSkills { groupId id freeText prefLabel relevance }
}
fragment JobPubOpeningFragment on JobPubOpeningInfo {
    status postedOn publishTime sourcingTime startDate deliveryDate
    workload contractorTier description
    info { ...JobPubOpeningInfoFragment }
    segmentationData { ...JobPubOpeningSegmentationDataFragment }
    sandsData { ...JobPubOpeningSandDataFragment }
    category { name urlSlug }
    categoryGroup { name urlSlug }
    budget { amount currencyCode }
    annotations { customFields tags }
    engagementDuration { label weeks }
    extendedBudgetInfo { hourlyBudgetMin hourlyBudgetMax hourlyBudgetType }
    attachments @include(if: $isLoggedIn) { fileName length uri }
    clientActivity {
        lastBuyerActivity totalApplicants totalHired
        totalInvitedToInterview unansweredInvites invitationsSent
        numberOfPositionsToHire
    }
    deliverables deadline
    tools { name }
}
fragment JobQualificationsFragment on JobQualifications {
    countries earnings groupRecno languages localDescription
    localFlexibilityDescription localMarket minJobSuccessScore
    minOdeskHours onSiteType prefEnglishSkill regions risingTalent
    shouldHavePortfolio states tests timezones type
    locationCheckRequired
    group { groupId groupLogo groupName }
    location { city country countryTimezone offsetFromUtcMillis state worldRegion }
    locations { id type }
    minHoursWeek @skip(if: $isLoggedIn)
}
fragment JobAuthDetailsOpeningFragment on JobAuthOpeningInfo {
    job { ...JobPubOpeningFragment }
    qualifications { ...JobQualificationsFragment }
    questions { question position }
}
fragment JobPubBuyerInfoFragment on JobPubBuyerInfo {
    location { offsetFromUtcMillis countryTimezone city country }
    stats {
        totalAssignments activeAssignmentsCount hoursCount
        feedbackCount score totalJobsWithHires
        totalCharges { amount }
    }
    company {
        name @include(if: $isLoggedIn) companyId @include(if: $isLoggedIn)
        isEDCReplicated contractDate
        profile { industry size }
    }
    jobs {
        openCount postedCount @include(if: $isLoggedIn)
        openJobs { id uid: id isPtcPrivate ciphertext title type }
    }
    avgHourlyJobsRate @include(if: $isLoggedIn) { amount }
}
fragment JobAuthDetailsBuyerWorkHistoryFragment on BuyerWorkHistoryItem {
    isPtcJob status isEDCReplicated isPtcPrivate
    startDate endDate totalCharge totalHours
    jobInfo { title id uid: id access type ciphertext }
    contractorInfo { contractorName accessType ciphertext }
    rate { amount }
    feedback { feedbackSuppressed score comment }
    feedbackToClient { feedbackSuppressed score comment }
}
fragment JobAuthDetailsBuyerFragment on JobAuthBuyerInfo {
    enterprise isPaymentMethodVerified
    info { ...JobPubBuyerInfoFragment }
    workHistory { ...JobAuthDetailsBuyerWorkHistoryFragment }
}
fragment JobAuthDetailsCurrentUserInfoFragment on JobCurrentUserInfo {
    owner
    freelancerInfo {
        profileState applied devProfileCiphertext hired
        application { vjApplicationId }
        pendingInvite { inviteId }
        contract { contractId status }
        hourlyRate { amount }
        qualificationsMatches {
            matches {
                clientPreferred clientPreferredLabel
                freelancerValue freelancerValueLabel qualification qualified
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
        hiredApplicantNames topClient
        opening { ...JobAuthDetailsOpeningFragment }
        buyer { ...JobAuthDetailsBuyerFragment }
        currentUserInfo { ...JobAuthDetailsCurrentUserInfoFragment }
        similarJobs { id uid: id ciphertext title snippet }
        workLocation {
            onSiteCity onSiteCountry onSiteReason
            onSiteReasonFlexible onSiteState onSiteType
        }
        phoneVerificationStatus { status }
        applicantsBidsStats {
            avgRateBid { amount currencyCode }
            minRateBid { amount currencyCode }
            maxRateBid { amount currencyCode }
        }
        specializedProfileOccupationId @include(if: $isFreelancerOrAgency)
        applicationContext @include(if: $isFreelancerOrAgency) {
            freelancerAllowed clientAllowed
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
    return [
        {
            "name": r["name"],
            "value": r["value"],
            "domain": r["host"],
            "path": r["path"] or "/",
            "secure": bool(r["isSecure"]),
        }
        for r in rows
    ]


async def main():
    print(f"Extracting cookies from {COOKIES_SQLITE}")
    cookies = extract_cookies(COOKIES_SQLITE)
    print(f"Got {len(cookies)} cookies")

    async with AsyncCamoufox(headless=True) as browser:
        ctx = await browser.new_context()
        if cookies:
            await ctx.add_cookies(cookies)
        page = await ctx.new_page()

        print("Navigating to upwork.com...")
        await page.goto("https://www.upwork.com", wait_until="networkidle", timeout=30000)

        # Get token from sessionStorage (like the extension does)
        token = await page.evaluate(
            """() => sessionStorage.getItem('visitor_gql_token') ||
                         sessionStorage.getItem('visitor_topnav_gql_token') ||
                         sessionStorage.getItem('visitor_gql_token_v2')"""
        )

        if not token:
            # Try going to a specific job page
            print("No token on root, navigating to job page...")
            await page.goto(
                "https://www.upwork.com/jobs/~022047961680505338458",
                wait_until="networkidle",
                timeout=30000,
            )
            token = await page.evaluate(
                """() => sessionStorage.getItem('visitor_gql_token') ||
                             sessionStorage.getItem('visitor_topnav_gql_token') ||
                             sessionStorage.getItem('visitor_gql_token_v2')"""
            )

        print(f"Token found: {token[:30]}... (len={len(token) if token else 0})")

        if not token:
            keys = await page.evaluate(
                "() => Object.keys(sessionStorage).filter(k => k.length > 3)"
            )
            print(f"No token! sessionStorage keys: {keys}")
            return

        # Test 1: gql-query-get-auth-job-details
        print(f"\n--- Testing ?alias={ALIAS} ---")
        url = f"{GRAPHQL_ENDPOINT}?alias={ALIAS}"
        payload = {
            "query": QUERY,
            "variables": VARIABLES,
            "operationName": "JobAuthDetailsQuery",
        }

        result = await page.evaluate(
            """async () => {
                const r = await fetch(\""""
            + url
            + """", {
                    method: "POST",
                    headers: {
                        "Authorization": "Bearer " + window.__test_token,
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(window.__test_payload)
                });
                let json;
                try { json = await r.json(); }
                catch(e) { return { __http_status: r.status, __parse_error: String(e) }; }
                json.__http_status = r.status;
                return json;
            }"""
        )

        # Inject token and payload
        await page.evaluate("(t) => { window.__test_token = t; }", token)
        await page.evaluate("(p) => { window.__test_payload = p; }", payload)

        result = await page.evaluate(
            """async () => {
                const r = await fetch(\""""
            + url
            + """", {
                    method: "POST",
                    headers: {
                        "Authorization": "Bearer " + window.__test_token,
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(window.__test_payload)
                });
                let json;
                try { json = await r.json(); }
                catch(e) { return { __http_status: r.status, __parse_error: String(e) }; }
                json.__http_status = r.status;
                return json;
            }"""
        )

        print(f"HTTP status: {result.get('__http_status')}")
        if "errors" in result:
            print(f"GraphQL errors: {result['errors']}")
        if "data" in result and result["data"]:
            d = result["data"].get("jobAuthDetails")
            if d:
                opening = d.get("opening", {})
                job = opening.get("job", {})
                buyer = d.get("buyer", {})
                print(f"SUCCESS! opening.title: {job.get('title', '(no title field)')}")
                print(f"  description (first 80): {job.get('description', '')[:80]}")
                print(f"  clientActivity: {job.get('clientActivity')}")
                print(f"  buyer.enterprise: {buyer.get('enterprise')}")
                print(f"  workHistory items: {len(buyer.get('workHistory') or [])}")
            else:
                print(f"data.jobAuthDetails is null/falsy: {d}")
        else:
            print(f"Full response: { {k: v for k, v in result.items() if k != '__http_status'} }")

        # Test 2: Also try gql-query-jobauthdetails for comparison
        print(f"\n--- Testing ?alias=gql-query-jobauthdetails (comparison) ---")
        url2 = f"{GRAPHQL_ENDPOINT}?alias=gql-query-jobauthdetails"
        result2 = await page.evaluate(
            """async () => {
                const r = await fetch(\""""
            + url2
            + """", {
                    method: "POST",
                    headers: {
                        "Authorization": "Bearer " + window.__test_token,
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(window.__test_payload)
                });
                let json;
                try { json = await r.json(); }
                catch(e) { return { __http_status: r.status, __parse_error: String(e) }; }
                json.__http_status = r.status;
                return json;
            }"""
        )
        print(f"HTTP status: {result2.get('__http_status')}")
        if "errors" in result2:
            print(f"GraphQL errors: {result2['errors']}")
        if "data" in result2 and result2["data"]:
            d2 = result2["data"].get("jobAuthDetails")
            print(f"jobAuthDetails present: {bool(d2)}")
            if d2:
                print(f"  description (first 60): {d2.get('opening', {}).get('job', {}).get('description', '')[:60]}")


if __name__ == "__main__":
    asyncio.run(main())
