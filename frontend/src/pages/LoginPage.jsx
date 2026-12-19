import PagePlaceholder from '../components/common/PagePlaceholder.jsx'

export default function LoginPage() {
  return (
    <div className="p-8">
      <PagePlaceholder
        title="Sign in"
        purpose="Credentials are verified by the backend against an Argon2id hash and the session is issued as an HttpOnly cookie."
        phase="Phase 2"
      />
    </div>
  )
}
