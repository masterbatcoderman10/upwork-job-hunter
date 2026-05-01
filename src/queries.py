"""GraphQL query strings for Upwork API.

All field paths are derived from confirmed schema research in PRD.md
(Sections 2.3 Feed Schema, 2.5 Detail Schema) and authentication-method.md.

Endpoints (all POST to https://www.upwork.com/api/graphql/v1):
  alias=mostRecentJobsFeedQuery    → FEED_QUERY
  alias=gql-query-jobauthdetails   → FEED_DETAIL_QUERY
  alias=user-context               → AUTH_VERIFY_QUERY
"""

GRAPHQL_ENDPOINT = "https://www.upwork.com/api/graphql/v1"

FEED_ALIAS = "mostRecentJobsFeedQuery"
FEED_OPERATION = "MostRecentJobsFeedQuery"

DETAIL_ALIAS = "gql-query-jobauthdetails"
DETAIL_OPERATION = "JobAuthDetailsQuery"

AUTH_ALIAS = "user-context"


AUTH_VERIFY_QUERY = """
query {
  user { id rid nid }
  requestMetadata { sudo }
}
""".strip()


FEED_AUTH_PROBE_QUERY = """
query MostRecentJobsFeedQuery($limit: Int) {
  mostRecentJobsFeed(limit: $limit) {
    results { id }
    paging { total count }
  }
}
""".strip()


FEED_QUERY = """
query MostRecentJobsFeedQuery($limit: Int) {
  mostRecentJobsFeed(limit: $limit) {
    results {
      id
      ciphertext
      recno
      title
      description
      tier
      tierText
      tierLabel
      enterpriseJob
      premium
      isApplied
      duration
      engagement
      freelancersToHire
      connectPrice
      prefFreelancerLocationMandatory
      hourlyBudget { type min max }
      amount { amount currencyCode }
      skills {
        id
        prefLabel
      }
    }
    paging {
      total
      count
    }
  }
}
""".strip()


FEED_DETAIL_QUERY = """
query JobAuthDetailsQuery($id: ID!, $isFreelancerOrAgency: Boolean!, $isLoggedIn: Boolean!) {
  jobAuthDetails(id: $id) {
    hiredApplicantNames
    topClient
    opening {
      job {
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
        segmentationData {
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
        sandsData {
          occupation {
            freeText
            ontologyId
            prefLabel
            id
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
      qualifications {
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
      }
      questions {
        question
        position
      }
    }
    buyer {
      enterprise
      isPaymentMethodVerified
      info {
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
        workHistory {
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
    }
    currentUserInfo {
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
    similarJobs {
      id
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
}
""".strip()
