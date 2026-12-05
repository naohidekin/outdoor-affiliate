"""Send a reviewed, copyable Threads draft via Camp's existing Slack delivery."""
import json
from pathlib import Path

from editorial_learning import threads_preview, threads_preview_path
from ledger import fingerprint, valid_review, valid_social_images
from reporting import _atomic, _now


PROFILE = 'https://www.threads.com/@camp_gear_lab'


def deliver_manual(root, job, slack, known_parents, check_image):
    """Caller holds the editorial runner lease. Never repeat an uncertain send."""
    social = job.get('social') or {}
    proposal, review = social.get('proposal'), social.get('review')
    if not isinstance(proposal, dict) or not isinstance(review, dict):
        return
    draft = threads_preview(job, proposal, review)
    if not draft:
        return
    path = threads_preview_path(root, draft)
    if path.is_symlink() or not path.is_file():
        return
    if json.loads(path.read_text()) != draft or draft['sourceSocialRevision'] != social.get('revision'):
        raise ValueError('threads_preview_binding_mismatch')
    valid_review(review, social['revision'])
    valid_social_images(job, proposal)

    identity = {'articleRevision': draft['articleRevision'], 'account': PROFILE,
                'text': draft['text'], 'imageSha256s': [image['sha256'] for image in draft['images']]}
    delivery_id = fingerprint(identity)
    marker = Path(root) / 'threads-slack-deliveries' / (delivery_id + '.json')
    if marker.is_symlink():
        raise ValueError('threads_slack_marker_invalid')
    if marker.exists():
        return json.loads(marker.read_text())

    article = job['bundle']['article']
    heading = '【Threads手動投稿用】' + article['title']
    fields = [{'type': 'section', 'text': {'type': 'mrkdwn', 'verbatim': True,
               'text': f'<{PROFILE}|ギア男 @camp_gear_lab> に投稿する案です。下の本文と画像をお使いください。'}},
              {'type': 'section', 'text': {'type': 'plain_text', 'text': draft['text']}}]
    for image in draft['images']:
        check_image(image)
        image_url = slack.image_delivery_url(image, job['bundle'])
        fields.append({'type': 'image', 'image_url': image_url, 'alt_text': article['title'][:200]})
    dest = slack.article_thread(article, known_parents)
    state = {'status': 'in_flight', 'at': _now().isoformat(), 'articleId': job['id'],
             'draftSha256': draft['draftSha256'], 'manualPosting': True,
             'channel_id': dest.scope['channel_id'], 'thread_ts': dest.scope['thread_ts']}
    _atomic(marker, state)
    receipt = dest.post(heading, fields)
    if receipt.get('verified') is not True:
        raise ValueError('threads_slack_delivery_unknown')
    state = {**state, 'status': 'verified', 'message_ts': receipt['message_ts']}
    _atomic(marker, state)
    return state
