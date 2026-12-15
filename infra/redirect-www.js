// CloudFront viewer-request function: send www.usdol-wage-determinations.com to the bare domain, path and query kept
function handler(event) {
  var request = event.request;
  var host = request.headers.host.value;
  if (host.indexOf('www.') !== 0) {
    return request;
  }
  var query = [];
  for (var name in request.querystring) {
    var parameter = request.querystring[name];
    var values = parameter.multiValue ? parameter.multiValue : [parameter];
    for (var i = 0; i < values.length; i++) {
      query.push(name + '=' + values[i].value);
    }
  }
  var location = 'https://' + host.substring(4) + request.uri + (query.length ? '?' + query.join('&') : '');
  return {
    statusCode: 301,
    statusDescription: 'Moved Permanently',
    headers: {location: {value: location}},
  };
}
